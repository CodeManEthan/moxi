# Cloud report: rounds, the board's queue read

effort: high

Start commit: `7f3263356ce0ff8d2889b6e92b353c7da636b592` (the parent of the tip of
`origin/claude/cloud-hd-b11-home-rounds-facts`). Branch: `claude/cloud-hd-b11-f1-queue-read`.
Build commit: `dd0704716b860fee6da1a0a69a8ca05365a8d6a8`.

None of the three parts was in the start commit. I built all three. Nothing in the code
conflicted with the task. `queue_file.py` is unchanged.

## What I built, file by file

- `packages/rounds/src/moxi_rounds/pagehandlers.py`
  - `Board.queues`: the queue files the board keeps, by path. Each one is held open by a
    `contextlib.ExitStack` that has entered `queue_file.kept(repo)`, so the file stays
    kept from one gather to the next.
  - `Board._members` (this was the module function `_members`): it reads each wanted
    queue repo's members through the file the board keeps, and enters `kept` on a repo's
    first need. When it is done it lets go of every kept file whose repo had no open
    build in that gather (or is no longer a queue repo). The rules for what counts as
    waiting are unchanged (`queue_file.read(repo).queued()`, then `.key`). A queue that
    can't be read still gives no members, and the failure is still logged once per class.
  - `Board.close()`: lets go of every file the board keeps, under the board's lock. A
    later gather keeps them again. `kept` counts its blocks, so two boards can hold the
    same file.
  - `atexit.register(BOARD.close)`: the page server's board lets go at process exit. This
    is how `moxi_turns.pagehandlers` stops its reader.
  - In `Board._gather_all`, `session_work.of_part(kept.part)` now runs inside the `try`
    that guards each round. An error from it gives that round its own `unreadable` row,
    and `UnfencedTest` still passes through. `of_part` still catches `ValueError` itself
    and returns None, so such a round keeps its row and has no work, as before.
  - Module docstring: one new paragraph ("The queues") and one sentence on a round whose
    part or work can't be made.
- `packages/rounds/tests/page_kit.py`: the one line in `under`, now
  `if key in ("HOME", "USERPROFILE") or key.startswith("XDG_") or _LOCATOR.fullmatch(key):`.
- `packages/rounds/tests/test_session_work.py`: the `fresh` fixture closes its board after
  each test. I also added a `queued` fixture (wren as a queue project, with alpha's B4
  joined and ten CI reads written as another process writes them), its helpers, and the
  tests below.

`session_work.py`, `test_page.py`, the README and the CHANGELOG are unchanged. No sentence
in the README or CHANGELOG became untrue: the README says nothing about how the queue is
read.

## The tests I added (all in `tests/test_session_work.py`)

- `test_a_gather_after_one_appended_line_parses_that_line_alone`: counts `json.loads`
  calls in `queue_file`'s reader during the second gather after one line is appended. It
  asserts exactly 1. On the start commit it goes red: that gather parses the whole file
  twice, once for `_members` and once for `telling.unresolved_rows`.
- `test_the_member_appended_shows_at_the_next_gather`: beta's B1, once appended, reads
  `waiting to land` in the next gather.
- `test_a_queue_file_replaced_between_gathers_reads_as_its_new_file`: the file is
  replaced with `os.replace`. The old member is gone and the new one shows.
- `test_a_queue_file_cut_short_between_gathers_reads_as_what_is_left`: the file is
  rewritten in place, shorter. The board reads what is left.
- `test_a_queue_file_taken_away_gives_no_member_until_it_is_there_again`: with the file
  deleted there are no members. Once it is written again, its member shows.
- `test_a_last_line_with_no_line_end_counts_once_its_line_end_is_written`: a half-written
  line is left out and the earlier members still show. Once its line end is written,
  the line counts. On the start commit it goes red, because there the half line made the
  whole queue unreadable.
- `test_a_queue_that_can_t_be_read_gives_no_member_and_is_logged_once`: across two
  gathers the board still reads `up`, the build reads `building`, and the failure is
  logged once.
- `test_closing_the_board_lets_its_kept_queue_file_go`: two boards hold one file, and it
  stays kept until both are closed. A later gather keeps it again. Once the repo is no
  longer a queue repo, a gather lets it go.
- `test_a_round_whose_work_raises_has_its_own_unreadable_row_and_the_board_stands`:
  `builds_of` raises `RuntimeError` for gamma. The board stays `up`, gamma gets its own
  `unreadable` row, and the other seven rounds and their work are still there. On the
  start commit this raises out of `current()`.

Against the start commit's `pagehandlers.py`, the count, half-line, close and
`RuntimeError` tests fail. Every test also errors at teardown there, because that Board
has no `close`.

None of these tests waits on time, a process or a socket, so the five-runs rule doesn't
apply.

## Measurement

How I made the file: a script outside the repo pointed `HOME` and every `XDG_*` at a
throwaway folder and wrote a rounds config with one queue project, `proj`. It then wrote
`queue.jsonl` directly, with the same event shapes and the same JSON as `append`:

- 100 batches, each with 2 `join`s and a `batch` (`built`);
- 196 `run` events per batch, each a `read` of CI with `runs`, `workflows` (one workflow
  of 18 jobs, each with name, status, conclusion, id, url and times), `status_argv`,
  `ids_argv` and `at_s`;
- for each batch but the last, `batch` (`ended`) and 2 `left`s.

The result is **20,197 lines, 85.1 MB**. The three appends between reads used the
module's own `queue_file.append`. Each read is the board's member read for one queue
repo with one open build: `_members` at the start, `Board._members` after the change.
Time and memory came from separate runs, because `tracemalloc` slows the parse down.

| | first read | each read after one append | memory held after a read | peak during a read |
|---|---|---|---|---|
| start commit | 1.73 s | 1.56, 1.56, 1.07 s | 0.1 MB | 467 MB |
| this change | 0.97 s | 0.045, 0.049, 0.051 s | 296 MB | 297 MB |

After the change, what is left of each read is folding the kept events (about 50 ms). No
line is parsed twice.

## Suites run (all as an ordinary user, umask 022, `UV_PYTHON=3.12`)

- While working: `test_session_work.py` 13 passed. `test_page.py`, `test_page_gather.py`,
  `test_page_name.py` and `test_session_work.py` together: 105 passed (20.9 s).
- `tests/test_browser_home_questions.py -m browser`: **12 passed** (33.6 s), with
  `PLAYWRIGHT_BROWSERS_PATH` pointing at a folder of symlinks named for build 1248 that
  lead to the installed 1243 builds.
- The whole rounds suite, once, after the change. It ran in three chunks of test files so
  each fit the 1500 s bound:
  - 4069 passed, 1 skipped (520 s);
  - 3898 passed, 2 skipped (428 s);
  - 3361 passed, 2 skipped, 68 failed (324 s).
  - Total: **11,328 passed, 5 skipped, 68 failed, 1272 s wall**.
- Every one of the 68 failures is in `tests/test_rule.py`, and they come from the sandbox:
  `moxi rounds: error: unrecognized arguments: Q1`. The sandbox's Python 3.12.3 `argparse`
  refuses the question id written after the options. With my change stashed, `test_rule.py`
  fails the same way on the start commit (68 failed, 102 passed).
- Not run here: Windows and macOS. They are run elsewhere afterwards. The `USERPROFILE`
  line only matters on Windows.

## Static checks

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times and reads all pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, from one finding only: the known
  deptry `_wmi` in `packages/moxi-dev/tests/test_kit.py`. Every rounds step passes,
  including the import contracts (3 kept, 0 broken).

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 7f3263356ce0ff8d2889b6e92b353c7da636b592 .`
exited **0** and printed nothing besides uv's own warnings, after both commits, and again
after this report was amended. I also read the whole diff myself and found no home path,
machine name, user name, token or key.

## Decisions the task left open

- **The memory the board now holds (major, forecloses nothing).** `kept` keeps every
  parsed event, so the page server holds about 3.5 times the queue file's size per queue
  repo with an open build: 296 MB for the 85 MB file. It lets go when the repo has no open
  build, or at exit. Holding less would mean changing `queue_file.py`, which this task
  excludes.
- **A half-written last line (minor).** While the file is kept, a last line with no line
  end is left for the next gather. On the start commit that line made the whole queue
  unreadable for the gather (no members, logged). Every complete line counts exactly as
  before.
- **Which repos are kept (minor).** Only queue repos with an open build are kept, and the
  others are let go at the next gather. A repo whose builds all end has its file let go,
  and it is parsed whole again if a build opens later.

## For the lead, before the local checks

- `telling.unresolved_rows()` runs in every gather and reads **every** repo's queue file.
  While the board keeps a file, that read is incremental too, because `kept` applies to
  the whole process. For a queue repo with no open build, it still parses the whole file
  in every gather. I left that alone because the task limits the change to `_members`.
- From before this change, and still there: a queue file with a line that is not JSON
  makes `telling.unresolved_rows()` raise out of the gather. No `try` guards it, so
  `Board.current()` raises. That is why the "can't be read" test makes `Queue.queued`
  raise rather than writing a bad line.
- Test boards in other files (`test_page_name.py`, `test_page_gather.py`, ...) are not
  closed. They keep no queue file unless a queue repo has an open build, and none of
  their worlds has one. Those files are outside this change.
- No deploy step: no config, setting or store migration.

# B1 build of moxi/fixes-sessions-2 (cloud session)

Builder's report for stage B1, written in a cloud session in place of `b1-build.md` in the round folder. Branch `claude/cloud-build-fxse2-b1`, base `5de951b9426803350347e05169db523fd9cf1114`. No slice was committed on the branch before this build.

## Slice 1: the 3 fixes of small-fixes.md

| Fix | Result | Commit |
| --- | --- | --- |
| `thread-box-squeezed-under-open-levels-panel` | **left out**: the cause is not in `thread-page.ts` (below) | none |
| `sessions-request-pages-take-five-seconds-to-settle-in-shots` | **made** | `efb3bcda`, with `c12e379c` (the kit's `settled` reached through `importorskip`, which the lint step asked for) |
| `sessions-strict-reader-limits-outlive-turns-faster-shell-reader` | **made otherwise**: the three checks' covered limits are gone; the start-first reading inside `_check_readable` stays, since turns' speed doesn't cover it | `24d79949` |

Changed test files, for the lead's Windows and macOS runs: `packages/sessions/tests/test_browser_asks.py`, `packages/sessions/tests/test_strictread.py`.

### thread-box-squeezed-under-open-levels-panel: left out

What I found, measured in Chromium on the fix's page (`claude/0190b000-0000-7000-8000-000000000a11`, seeded the way `test_render_thread_with_mail` seeds it, 1280 by 900, levels panel open):

- No box is sized to the window, and nothing shares out the window's height. The page already scrolls as a whole: the document is 1572 px tall in a 900 px viewport. The head (`div[data-part=head]`, panel included) runs from y 209 to 587. The thread (`section[data-part=window]`) runs from 603 to 1221, its full height. The dock (`div[data-part=dock]`, `position: sticky; bottom: 0`, comms' send box in it) covers y 727 to 900 of the viewport.
- So the "strip of about 125 px" is just what shows at scroll 0, between the bottom of the head (587) and the top of the sticky dock (727). In a real browser the thread scrolls into view under the head and nothing is lost. I checked a viewport shot at scroll 500: the whole thread shows above the dock, the You label included.
- Part of the thread is in no tile because of the shot kit, not the page. `moxi_ui.testing.browser._tiles` takes each tile with `page.screenshot(full_page=True, clip=...)`. In a full-page capture Chromium keeps the sticky dock where it sits in the first viewport (y 727 to 900), so the dock covers that band of the document in tile 1. Tile 2 starts at document y 900 and has no dock. The thread's content between y 727 and 900 ("Fix the tooltip", the mail line and the You label at the band's edge) is in neither tile. "No scrollbar shows" is the full-page capture too.
- The fix's likely mends (a floor height for each box, or letting the page scroll as a whole) change nothing here: the thread box is already its full height, and the page already scrolls. A mend that would change the pictures is either in the kit (`packages/ui/src/moxi_ui/testing/browser.py`, another package: shoot tiles by scrolling the viewport, or account for sticky elements) or a change to the dock's sticky placement in `thread-page.ts`. Moving the dock would change a behaviour the page's header comment names ("The dock stands at the window's bottom") and the fix's text doesn't ask for that.
- The sibling entry `thread-head-box-squeezed-under-waiting-requests` (notes `small-fixes.md`), which the fix says to mend together with this one, reads like the same capture effect: content hidden under the sticky dock in full-page tiles, worst at 390, where the dock is tallest. I did not measure that one.

So the fix is left out, with the cause above. It goes back to wait (`moxi rounds fix back moxi thread-box-squeezed-under-open-levels-panel --reason "cause is the shot kit's full-page tiles under the sticky dock, not thread-page.ts"`), and should be re-filed against ui's shot kit. That is for the lead; I ran no rounds command.

### sessions-request-pages-take-five-seconds-to-settle-in-shots: made, efb3bcda and c12e379c

Found first, as the fix asks. I logged the page root's `data-reading` mark at each animation frame, and every fetch and push event, in one seeded context of `#requests-one`, on the list and on the thread page `claude/…0002`. In both pages the mark fell to 4 (list) or 5 (thread) within about 0.9 s. It then held until about 5.75 s, about 4.9 s after the push stream opened, and then fell to none at once. That is `FIRST_VALUE_MS` (5,000 ms in `packages/ui/web/src/reading-model.ts`): `client.ts` counts each `subscribe` as a read out until its first value comes, or until 5 s pass. The push events the page saw were `ui.modules`, `ui.pins`, `cache.clocks`, `launcher.launches`, `launcher.sessions`, `rounds.rounds` and `moxi.state`. No first value ever came for the page's subscriptions to `comms.roster`, `launcher.running`, `turns.interactions`, `turns.sessions` and, on the thread, `turns.chat`.

Each of those five is dropped by the test's own stand-ins: `_DROP_TURNS` (turns' chat, interactions and sessions), `Around`'s `_DROP` (comms' roster and turns' sessions), and `running_topic(None)` (launcher's running). The stand-ins re-send a turns value only once the test publishes one (`_SEND_INTERACTIONS` and `_SEND_SESSIONS` start at `null`), and the shot contexts never publish. So these are requests no stand-in answers, and the fix answers them in the test. The page itself does not wait.

Built, in `test_browser_asks.py` only:
- `_FIRST_VALUES`, an init script that puts each given topic's value as the first event of every push stream that asks for it.
- `first_values(stubs)`, which takes each value from what the stand-ins' own routes answer (`_roster`, `_running`, `_interactions`, `_live`; `[]` for `turns.chat`), so the page draws what it drew from its reads.
- The file's `ui_contexts` fixture, which seeds the render tests' contexts, the shot contexts included, now adds it for all five cases.
- A new test, `test_the_shot_pages_settle_well_before_a_first_value_would_time_out[one|several|long|window|window-no-launch]`, holds each case's list page and thread page to `settled(page, wait_ms=2_500)`.

The test reaches the kit's `settled` through `pytest.importorskip("moxi_ui.testing.browser")`, as sessions' other browser tests reach ui. A plain import first broke sessions' import contract (`moxi-dev check --only lint`), and `c12e379c` mends it. With the init script left out, all five cases fail (`data-reading="4"` after 2500 ms). With it they pass. I ran the test five times under `-n 2`, all green (19.2 to 22.0 s a run). The whole file in Chromium: 32 passed.

Not done here: the fix's proof, the ten pages' pictures before and after, and the whole render set's seconds before and after on mini-1. That's owed, below.

### sessions-strict-reader-limits-outlive-turns-faster-shell-reader: made otherwise, 24d79949

First step, as asked: confirm the released reader covers what each check refuses. `packages/turns/src/moxi_turns/guards/shell.py` is unchanged since the release commit of moxi-turns 0.2.13 (`2a3a26aa`), and it imports nothing of turns. So I timed that file directly, best of 3 for `read_shell`, plus `command_word_index` and `shell_scripts`, at doubling sizes (2,000 to 16,000 repeats; 64 Ki to 512 Ki characters for long words). Every case grew linearly:

| What the check refused | 16,000 repeats (or 512 Ki chars) |
| --- | --- |
| sh `time` / `!` / `if` / `{` / `function f` openers | 51 / 36 / 42 / 42 / 101 ms |
| sh assignments holding a `${` | 94 ms |
| PowerShell assignment targets (`$a = ` × n) | 140 ms |
| PowerShell words in one command | 34 ms |
| sh word with `${x:-` and 512 Ki of default (closed, unclosed, as an assignment) | 253 / 238 / 252 ms |
| sh `${a[` subscripts: `${a[x}`, `${#a[x}`, `${a[x:-y}`, `${a[x}y;`, `${a[` then 512 Ki of text | 80 / 83 / 94 / 136 / 161 ms |

Every row was about twice the time for twice the text. Openers and subscripts nested without end make the reader stop with no commands, which the strict reader already refuses as nested too deep.

Taken out of `strictread.py`:
- `_unchained` and `_check_chains`, with `_CUT`, `_splits_long`, `_opening`, `_ps_opening` and their regexes (`_OPENERS`, `_SH_OPENS`, `_PS_OPENS`, `_PS_TARGET`, `_SPLITS`, `_INDEXED`, `_INDEX_ENDS`).
- The subscript look and the chain cuts in `_check_readable`.
- The public constants `CHAINED`, `PS_WORDS`, `SPLIT_CHARS` and `INDEX_CHARS`, removed from `__all__`. No other package uses them.
- The docstring paragraph that described these limits.
- A CHANGELOG entry.

Kept: the start-first reading in `_check_readable` (the start read first, then twice as much until the whole is next, against a copy of the budget). It isn't about the reader's speed. It refuses a text past the `WORDS` or `SHELL_CHARS` bound before turns reads all of it. Read whole, 1 MiB of `a;` takes turns' reader 5.0 s (`<<a ` × 256 Ki 2.2 s, `b ` × 512 Ki 1.2 s). `test_a_long_command_past_a_bound_is_refused_from_its_start` pins that, and it passes unchanged. Taking that out would cost guard calls seconds, which no one asked for. The module docstring keeps the paragraph's last clause in the bounds paragraph.

Tests (`test_strictread.py`):
- `test_a_command_that_opens_with_too_many_words_cant_be_read` became `test_a_command_that_opens_with_many_such_words_is_read`: the same 13 forms, 200 openers of each kind, read with no path found and no variable changed. The exception is `env -S '$(…)'`, which `changed_env` refuses for its own reason (env's words are known only as it runs).
- `test_as_many_words_as_may_open_a_command_are_read` became `test_a_path_after_many_words_that_open_a_command_is_read` (1,000 openers, then a path that is found).
- `test_a_long_chain_in_powershell_cant_be_read` became `test_a_long_chain_in_powershell_is_read` (1,000 targets, 2,000 words, and a path after each that is found).
- `test_a_call_past_a_bound_cant_be_read` lost its `SPLIT_CHARS` and `INDEX_CHARS` rows. It now also checks that a 70,000-character `${B:-…}` word, as an assignment and as an argument, and 2,000 `a${b[}` read, with a path after them found.
- `test_words_that_open_a_command_dont_multiply_the_readers_work` is kept unchanged; it counts turns' reader's lines, not wall time.

Against the old `strictread.py`, 14 of these fail. With the change, all 91 tests of the file pass.

### Tests and checks

- `packages/sessions/tests`, plain run (`-n 2`): **3253 passed, 13 skipped**, 71 s, at `24d79949`.
- sessions' browser suite in Chromium (`-m browser -n 2`, two parts by file): **462 passed, 24 skipped**: the first 15 files 291 passed, 2 skipped in 617 s; the other 14 files 171 passed, 22 skipped in 428 s. Run at `24d79949`, before `c12e379c`, which changes only how `test_browser_asks.py` imports `settled`. That file was run again after it: 32 passed.
- `packages/sessions/tests/test_browser_asks.py -m browser`: 32 passed (before the strict reader commit; that commit doesn't touch the page).
- `packages/memory/tests/test_snapshot_guard.py` (memory uses sessions' strict reading): 48 passed. sessions' guard tests (`test_guard*.py`, `test_readguard.py`, `test_cowork_guard.py`, `test_strictread.py`): 291 passed.
- `uv run --locked moxi-dev check --only names packages/sessions`: clean, before each commit. `ruff check` on the touched files: clean. `ruff format --check` would reformat `test_browser_asks.py`, at the base as well; the repo doesn't use ruff's formatter.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads and starts pass). `uv run --locked moxi-dev check --only lint packages/sessions`: failed once on the plain `moxi_ui` import in `test_browser_asks.py`, then passed (exit 0) after `c12e379c`.

### What the next slice must know

None follows. A re-filed fix 1 belongs to ui's shot kit (`_tiles` with a sticky element), not to sessions' page.

## Decisions

- **Fix 3 keeps the start-first reading of `_check_readable`** (minor). The fix names `_check_readable` among the checks to take out. Only its chain and subscript parts are covered by turns' speed: its reading of a long text's start first serves the word and text bounds, and turns doesn't make that unnecessary (5 s for 1 MiB read whole). It forecloses nothing: a later change can still drop it with a test that shows the cost is acceptable.
- **Fix 3 drops four public constants** (minor). `CHAINED`, `PS_WORDS`, `SPLIT_CHARS` and `INDEX_CHARS` leave `strictread.__all__`, as the fix and its source decisions ask ("with that paragraph and the limits it gives"). No package in the repo reads them. A caller outside the repo that imports them would break. The CHANGELOG says so.
- **Fix 2 answers the dropped topics only in the render tests' seeded contexts** (minor). The file's other tests keep their stand-ins as they were, since several hold or publish values on purpose. They still each wait up to 5 s at a press. Not changed, since the fix is about the shots. It forecloses nothing.
- **Fix 1 is left out** (major for the lead's planning, no code). Its cause is in ui's shot kit, another package, and the fix's text names `thread-page.ts` only.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the moxi checkout. 741 MiB, 35,640 files. The session found it already cloned, so I can't tell how long the clone took.
  - Read: `notes/designs/fixes-sessions-2/cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `round-note.md`, `slices-b1.txt`.
  - Searched for lines (not read whole): `notes/designs/hand-test-freeze/round-note.md` (B4.M40, B4.M47), `hand-test-freeze/takeover-survey.md`, `hand-test-freeze/drift-b4-htf-b4-m1.md`, `notes/small-fixes.md` (the sibling entry), `fixes-sessions-1/small-fixes.md`, `listed-fixes-render-set-minutes/b1-build.md` (the timing table), `new-lead-settings/render-b6.md` (L50).
  - Named but not in the copy: the comms messages `comms:4611686018427466975` and `comms:4611686018427467288` (fixes 1 and 2). I went on without them, from each fix's text. Also no earlier `b1-build.md` in the round folder; none was due, since this is the first build.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands: claim, next, check, merge-target, finish, switch and fix back;
  - mini-2 (Windows), mac-1 (macOS) and moxi remote run;
  - Firefox and WebKit runs, the render set, and a look at a render test's pictures;
  - the commit skill's step (`moxi repo rules`, the Commit-Check trailer): commits here carry no trailers and end with `[skip ci]`;
  - the commit and module-shaping skills: I read CONTRIBUTING.md instead and followed its CHANGELOG, comment and naming rules. A test-only commit carries no CHANGELOG entry, as in the repo's recent test commits.
- **Installed or worked around**:
  - uv's `native-tls`, the `checker` user, uv and the CA bundle copied, tini: about 1 min.
  - `uv sync --locked --all-packages` as checker: about 1 min, in the background while I read.
  - `npm ci`, for the web toolchain: under 1 min. It wasn't needed in the end, since no page source changed.
  - Playwright asks for Chromium revision 1248, and 1243 is the one preinstalled. I symlinked it under `/home/checker/.cache/ms-playwright`: about 1 min.
  - The test fence refused a probe's write outside its tmp, so I printed instead: under 1 min.
  - A probe that imported the asks test module with `*` re-ran its 27 tests (3.5 min) once.
- **Times (UTC)**: first command 19:30:37; last code push 20:29:42; the report's push follows at about 20:31. Test, check and probe runs took about 38 min of the session's roughly 61 min of wall time, about 60%.
- **Token count**: taken at 20:29:49 UTC from `/root/.claude/projects/-home-user/5235799c-9bdc-5826-a7d8-da697968ad02.jsonl`, each assistant message counted once by id: input_tokens 267, cache_read_input_tokens 22,258,810, cache_creation_input_tokens 223,977, output_tokens 67,433, over 142 requests.

## Hand-in

state: done
left: Windows proof of the changed tests, on mini-2: `uv run --locked python -m pytest packages/sessions/tests/test_strictread.py -n 2` and `uv run --locked python -m pytest packages/sessions/tests/test_browser_asks.py -m browser -n 2`
left: macOS proof of the same two commands, on mac-1
left: the new timed test five times under -n 2 on Windows and on macOS: `uv run --locked python -m pytest packages/sessions/tests/test_browser_asks.py -m browser -n 2 -k settle_well` (run five times)
owed: Firefox and WebKit runs of the asks file: `uv run --locked python -m pytest packages/sessions/tests/test_browser_asks.py -m browser -n 2 --ui-browser firefox` and the same with `--ui-browser webkit`
owed: fix 2's proof on mini-1: the ten request pages' pictures before (at 5de951b) and after (at the tip) equal wherever they hold still, and the whole render set's seconds before and after: `uv run --locked python -m pytest packages/sessions/tests/test_browser_asks.py -m render --ui-shots DIR`, then the full set
owed: a look at the render pictures and the render step at the tip, before the first check
owed: `moxi rounds fix back moxi thread-box-squeezed-under-open-levels-panel --reason "the cause is the shot kit's full-page tiles under the page's sticky dock (ui), not thread-page.ts"`, then re-filing it against ui's shot kit
owed: the round's check of the tip (`moxi rounds check moxi/fixes-sessions-2 B1 --wait`), from the lead or the queue

The slice is built: fixes 2 and 3 are in `efb3bcda`, `c12e379c` and `24d79949`, on `claude/cloud-build-fxse2-b1`. Fix 1 is left out with its cause established (section above). Nothing is uncommitted. No switch was added and there's no deploy step. The commission says the builder finishes; I hand in instead, and the lead queues the finish.

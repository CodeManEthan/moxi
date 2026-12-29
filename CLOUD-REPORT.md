# Stage B3 build: what the questions module says of a reply reaches every door

Branch `claude/cloud-build-rmw-b3`, base `32d8c2bb95744d04033242104f490c3d1a2b5b97`.
Both slices are built, committed and pushed. One package (comms), 16 files: the 13 the
design lists and the 3 the web build writes. No file outside the list, no second package.

## Slice 1: the provider's lines and the door

Commit `20be21e9` "comms: put what the questions module says of a reply among the send's notes".

**What it built**

- `sending.py`, `_after_post`: every line the asks provider answers about a reply, and
  every line of its failure, is said with `ctx.note` (it was `ctx.say`). `record`'s lines
  (a send's own questions) keep `ctx.say`; nothing else changed its call. The lines are
  worked out in one new private function, `_reply_lines`.
- The reply handed to `replied` gains `cures`, the context's own value (`cli`, `tool`,
  `connector`). A stand-in context without the attribute hands `cli`, as the rest of the
  file reads it.
- New constant `sending.STILL_OPEN` (see decision 1): at the connector's door a failure
  reads `not marked: <why>` and then this sentence, in place of the provider's commands.
- `asks.py`: the contract's text for `replied` names `cures`, says where the lines show,
  and says which doors get the commands.

**Tests** (stand-in providers only; no harness, no real clock)

- `tests/test_asks.py`, 6 new and 1 changed: the terminal's `reply` prints the line, and
  the failure with its command, bare, once, after the send's own lines, and two lines
  more than a plain reply (this pins that the terminal prints what it printed); `api.send`
  keeps them in `notes`; comms' `reply` tool shows the three lines in order once and lists
  them in `notes`, with `cures` `tool`; a provider that reads only the three old keys
  marks as before; a `replied` that raises is said as `not marked`; `_reply_lines` names a
  command only where one can run. The existing hand-over test now expects `cures: "cli"`.
- `tests/test_connector_tools.py`, 3 new: the connector's `send` with `reply_to` shows the
  line in its text and notes, with `cures` `connector`; on a failure it shows
  `not marked: lock held` and `STILL_OPEN`, no command, and its whole text passes the
  file's own check that the connector names nothing it lacks; `send_and_wait` has no
  `reply_to`, so it hands no reply to the provider.
- Runs: the two files, 74 and 88 passed. The whole comms suite at this commit:
  **8904 passed, 76 skipped** in 776 s (`-n 2`, browser tests deselected as a plain run
  does). `ruff check` on the four files: pass. `moxi-dev check --only names packages/comms`
  and `--only refs packages/comms`: exit 0.

**What the next slice had to know**: the page's send runs with `cures` `cli` (it goes
through `api._page_send`, which builds a plain context), so the page cannot be told apart
from the terminal by `cures`. Slice 2 settles that in the result, not in the context.

## Slice 2: the comms page, the README and the CHANGELOG

Commit `5753456f` "comms: show on the Comms page what was said of a reply".

**What it built**

- `sending.py`: `SendResult.reply_notes` (a tuple, last field, default empty): the
  provider's lines about a posted reply, and on a failure `not marked: <why>` and
  `STILL_OPEN`; never a command (decision 1). Empty on a check, a refusal, and every send
  that answered no message or whose reply was not handed over.
- `page.py`: `SENT` declares `reply_notes`, a list of strings; the module text and the
  comment over `SENT` say so.
- `pageacts.py`: `answered` carries `reply_notes`. `refused`, the page server's own
  refusal made without the verb's result, leaves the key out (decision 3).
- `web/src/box-model.ts`: `parseSendAnswer` reads `reply_notes` only as a list and keeps
  only its strings; anything else, the key's absence included, leaves the field out.
- `web/src/words.ts`: `SendAnswer.reply_notes` (optional); `sendWords` puts the notes
  after the delivery words in the line's `text`, each trimmed, an empty one dropped, and
  one with no end mark given a full stop (decision 4). A send that posted nothing shows
  none.
- Built with `npm run build` at the root: `web/page.js`, `web/send.js`,
  `web/build-stamp.txt` changed, and nothing else in any package.
- `README.md`: the questions passage says what a sender reads at each door, and the send
  box passage says what the line adds. `CHANGELOG.md`: one bullet at the top of Unreleased.
- `asks.py`: the contract's text now names the page as well.

**Tests**

- `tests/test_api.py`: the pin of `SendResult`'s fields gains `reply_notes`.
- `tests/test_page_acts.py`, 5 new, 4 changed: `/api/send` with `reply_to` answers the
  line, with `cures` `cli` and `by` `operator`; a failure answers the line,
  `not marked: lock held` and `STILL_OPEN`, and no command anywhere in the answer;
  `/api/check` and a send that answers no message answer an empty list; the answer holds
  only the lines about the reply though the result has other notes; the page server's own
  refusal has no key. The key pin, the too-long refusal and the two in-session refusals
  (made from the verb's result) now expect `reply_notes: []`.
- `web/test/box-model.test.mjs`, 5 new: the answer reads `reply_notes` (strings kept, any
  other value and no key read as none); a reply's line shows the note after the delivery;
  a failure shows the three lines in order once; an answer with no key or an empty list
  reads exactly as before; a send that posted nothing shows none.
- Runs at this commit's tree:
  - whole comms suite: **8909 passed, 76 skipped** in 823 s. It was run three times in
    all: once at slice 1; once on slice 2's first tree, where one test failed (see
    decision 3: `tests/test_page_acts_shell.py` pins the refused answer whole, and that
    file is not in the design's list); and once more after that was settled, because code
    and tests had changed.
  - Node: `npm test --workspace packages/comms/web`: 255 pass, 0 fail.
  - `npm run check`: "13 package(s), types and built files match". `moxi-dev stamp`: pass.
  - Chromium browser tests of comms (`-m browser`, `-n 2`), in two parts: `test_browser_page.py`,
    `test_browser_send_block.py`, `test_browser_words.py`: **73 passed** in 296 s (run
    again at the final tree, since `pageacts.py` changed after the first run: 73 passed);
    the other eight `test_browser_*.py` files: **62 passed** in 174 s.
  - The new and changed tests that use the rig's daemon and sockets, five times under
    `-n 2`: 62 passed each time.
  - `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
    machine, times, reads, starts all pass).
  - `moxi-dev check --only lint`: comms passes (import contracts kept, no dependency
    issue). The step exits 1 for one line in a package this build does not touch:
    `packages/moxi-dev/tests/test_kit.py:960 DEP001 '_wmi' imported but missing from the
    dependency definitions`. That file is byte for byte the base's, so it is red at the
    base as well; I did not run the lint at the base to see it.
- No render test was added: comms already has tests marked `render` that show its page
  with data (`tests/test_browser_page.py`, `tests/test_browser_words.py`).

## Decisions the design left open

1. **What B3 does so that a door that runs no command names none (the lead's call on the
   failed line). Weight: major; it is the one place this build goes past the design's
   text.** Where: `sending._reply_lines` and `sending.STILL_OPEN`.
   - The terminal and comms' tools: `not marked: <why>`, then each command, as before.
   - The connector (`cures` `connector`): `not marked: <why>`, then `STILL_OPEN`:
     "What was not marked is still open, and the agent that asked has been told." The
     provider's commands are dropped.
   - The page: its send has `cures` `cli`, and the file that would tell the context it is
     the page (`api/__init__.py`) is not in the design's list. So `SendResult.reply_notes`
     is always the no-command form, whatever the door, and the page shows it. The design
     says `reply_notes` is "the same lines and nothing else"; that holds whenever nothing
     failed. On a failure `reply_notes` has `STILL_OPEN` where the terminal's notes have
     the commands.
   - comms says "the agent that asked has been told" without knowing it from the
     provider's answer. With today's rounds it holds on the path that answers `failed`
     (the asker is told before the mark is written), but not when there is nobody to tell,
     and not surely when `replied` raises. The reply itself is posted either way.
   - Forecloses nothing: once rounds words its own lines by `cures`, comms can stop adding
     the sentence. It does mean the provider cannot today send a command to the page or
     the chat even if it wanted to.
   - "The command line goes ... to the asking agent" is not built: who is told is not
     this stage's.
2. **The page's `cures` is `cli`. Weight: minor.** The design names three values and says
   the send's own; the page's send has `cli`. A provider that words by `cures` will word
   for the terminal on a page reply (name `--message-file`, say). Decision 1 keeps
   commands off the page, but not a flag named inside a provider's line. A fourth value
   or a page context needs `api/__init__.py`. Forecloses nothing.
3. **The page server's own refusals leave `reply_notes` out. Weight: minor.**
   `tests/test_page_acts_shell.py`, not in the design's list, pins that refusal whole.
   Rather than widen to a 17th file, `pageacts.refused` stays as it was at the base; the
   route's declared answer allows a missing key, and the page reads it as none (the same
   reading the design asks for an older page server). Every answer made from the verb's
   result has the key. Forecloses nothing; adding the key later is one line and that pin.
4. **How the page joins the notes. Weight: minor.** They go in the receipt line's text
   after the delivery words, separated by spaces, with a full stop added to a note that
   has no end mark (`.`, `!`, `?`, `:`), so `... planner told` does not run into the next
   sentence. The words are the provider's; only that stop is the page's. The file that
   draws the line (`web/src/send.ts`) is not in the list, so the notes have no element
   or style of their own. Forecloses nothing.
5. **`send_and_wait`.** The design says the connector's `send_and_wait` shows the lines
   too. It takes no `reply_to`, so it never carries a reply; a test pins that it hands
   none over. Weight: note.
6. **The interface number stays at 15**, as the design says, though `SendResult` is
   public and gains a field. Weight: note.
7. **`reply_notes` on a send whose reply is not handed over** (an agent's reply, the
   setting off, no provider) is empty: nothing was asked. Weight: note.

No switch: this build adds no setting. No deploy step. No question for the operator.

Without the skills the brief names (commit, module-shaping), I went by `CONTRIBUTING.md`:
the new public names are one dataclass field (`reply_notes`, a plural noun for a tuple of
lines, beside `notes`) and one constant; the new function is private and its bool is
keyword-only (`runs_commands`); the CHANGELOG entry is one bullet at the top of Unreleased;
commit messages follow the log's style, with no trailers but `[skip ci]`.

## Any system

Changed test files, and the command for each system, from the repository's root:

```
uv run --locked python -m pytest packages/comms/tests/test_asks.py packages/comms/tests/test_api.py packages/comms/tests/test_connector_tools.py packages/comms/tests/test_page_acts.py -q -n 2
npm test --workspace packages/comms/web
```

Run here on Linux only. Nothing in the change reads a path, a shell or a platform.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, 733M (148M of it `.git`), 35,190 files
  outside `.git` (35,223 with it). It was cloned before the session's first command, so
  its clone time is not known. Read, all under `notes/designs/reply-marks-need-words/`:
  `cloud-prompt-b3.md`, `brief-b3-build-1.md`, `base-b3-1.md`, `design.md`,
  `fold-v2-notes.md`, `lead-notes.md`, `round-note.md`, `slices-b3.txt`. Sent to and not
  there: `b3-build.md` (the brief says to read earlier slices' sections in it; there were
  none, as no slice was committed, so nothing was missed) and earlier stages' build
  reports (B3 is the first stage; none exist). The module-shaping and commit skills are
  not files of the copy.
- **Not done here that a builder on the lead's computer does**:
  - the rounds commands (claim, next, check, merge-target, finish, switch): none run; no
    switch was needed.
  - the test machines: no Windows run, no macOS run.
  - the commit step: no `moxi repo rules`, no Commit-Check trailer.
  - skills: module-shaping and commit not loaded; `CONTRIBUTING.md` read in their place.
  - Firefox, WebKit, the render set and its judge, the font run: not made.
- **Installed or worked around**:
  - uv's `native-tls`, the `checker` user, uv and the CA bundle copied, `tini` by apt:
    under 1 minute together.
  - `uv sync --locked`: about 1 minute. `npm ci`: under 1 minute.
  - Chromium: Playwright asks for revision 1248 and the place has 1243. Symlinked
    `chromium-1243` and `chromium_headless_shell-1243` to the 1248 names under
    `/home/checker/.cache/ms-playwright`; all 135 browser tests ran on it. 1 minute.
  - Long runs (the whole suite, the browser parts) went detached with a log under
    `/home/checker`, one at a time.
  - `moxi-dev check --only names --package comms` is refused (`--package` does not go
    with `--only`); the package is given as a path instead. 2 minutes.
- **Times (UTC, 2026-12-29)**: first command 13:43:15; slice 1 pushed 14:01; slice 2
  pushed 14:53:37; this report's push follows. Of about 71 minutes to the second push,
  about 60 were test and check runs (three whole-suite runs of 13 to 14 minutes each,
  three browser parts of 13 minutes together, the static check 3, lint 3, the rest
  short).
- **Tokens**, from the session's transcript under `/root/.claude/projects/-home-user/`,
  each assistant message counted once by its id, taken at 14:53:54 UTC before this
  report was written: input_tokens 134; cache_read_input_tokens 11,294,293;
  cache_creation_input_tokens 186,901; output_tokens 49,906; requests 71.

## Hand-in

state: done
left: none
owed: Windows run of the changed tests: `uv run --locked python -m pytest packages/comms/tests/test_asks.py packages/comms/tests/test_api.py packages/comms/tests/test_connector_tools.py packages/comms/tests/test_page_acts.py -q -n 2`
owed: macOS run of the changed tests: the same command
owed: Firefox run of comms' browser tests: `uv run --locked python -m pytest packages/comms/tests -m browser --ui-browser firefox -n 2`
owed: WebKit run of comms' browser tests: `uv run --locked python -m pytest packages/comms/tests -m browser --ui-browser webkit -n 2`
owed: the render set of the comms page at the tip: `uv run --locked moxi-dev shots --root . --since 32d8c2bb95744d04033242104f490c3d1a2b5b97 --out <shots folder>` with the round's own arguments (`moxi rounds render` makes them), and a look at the pictures it writes
owed: the render judge of that set
owed: the font run of the comms page
owed: the scoped check of the tip (`moxi rounds check moxi/reply-marks-need-words B3 --wait`), which the lead or the queue sends
owed: `moxi repo rules` over the two commits, which carry no Commit-Check trailer

Both slices are built and pushed on `claude/cloud-build-rmw-b3`: slice 1 in `20be21e9`,
slice 2 in `5753456f`. Nothing is uncommitted but this report, which is the next commit.
The builder does not finish: the lead queues the check and the finish. Read decision 1
before the check: it is where the build follows the lead's call on the failed line past
the design's words, and it has comms say "the agent that asked has been told" on its own.

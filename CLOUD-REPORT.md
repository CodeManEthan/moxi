effort: high
Page part built: Node 22.24.0, built by the repo's own build.

# Cloud report: commands at a comms message leave `--said` out

Start commit: `79256da3b879879e864734477ea6dd89a5a2ce2d` (on `origin/ci/queue-79256da3b879-786`).
Branch: `claude/cloud-rw-b6-ruling-words-commands`. Build commit: `57753c7b18a3ca2689b257ff6c8f95356cd20052`.

## What the start commit already had

`rule` already reads the words from the message and refuses `--said` beside a comms pointer
(`heard.py`, `ruling.py`, the README's "The operator's words"). None of that changed. No new
interface number and no store step were needed.

## What was built, file by file (13 files, one commit)

- `src/moxi_rounds/answering.py`: the one place that decides, by the pointer's shape.
  - `from_message(record)` is true for a `pointers.COMMS` pointer and for `THIS_MESSAGE`.
  - `said_flag(record)` gives what follows `--text TEXT`: nothing at a message,
    ` [--said SAID unless PTR is comms:<digits>]` at the bare `PTR`, and ` --said SAID`
    at any other pointer.
  - `about_said(record)` gives the clause end: `; rule copies the operator's words from the
    message` at a message, `. SAID is the operator's words, copied unchanged` otherwise.
  - New constants: `FROM_MESSAGE`, `THIS_MESSAGE` (defined here now, and `pageacts.THIS_MESSAGE`
    is the same object), `PTR`, `SAID_UNLESS_MESSAGE`.
  - `wording`, `unmarkable`, `answer_text` and `replied_text` use these.
  - `__all__` now also names `COPIED`, `wording` and the new names.
- `src/moxi_rounds/asks.py`: a reply's mark that failed ends with `answering.about_said(pointer)`
  where it used to end with `COPIED`.
- `src/moxi_rounds/pageacts.py`:
  - `command` takes its words part from `answering.said_flag`. That covers its message's
    `THIS_MESSAGE`, the receipt's `comms:<id>`, and the `PTR` fix kept when comms is not
    installed (it now passes `answering.PTR`).
  - `message_text`'s heading for own-words answers and corrections now says
    `rule copies the words from this message`, and no longer explains a `SAID` that no command
    there holds.
  - The module docstring, `command`'s docstring and the `SAID` comment follow.
- `web/src/tray.ts`: `leadCommand` prints `--text TEXT [--said SAID unless PTR is comms:<digits>]`
  through a new exported `SAID_UNLESS_MESSAGE`, so the tray shows the server's `PTR` command.
- `src/moxi_rounds/web/page.js`, `answers.js` and `build-stamp.txt`: rebuilt with
  `npm ci --prefer-offline`, `npm run build` and `npm run check` ("13 package(s), types and built
  files match"). No other package's built files changed.
- `README.md`: two paragraphs were changed and one sentence added.
  - "The operator's answer reaching a question" says the command at a comms message holds no
    `--said SAID`.
  - The "agent the message goes to" bullet says the page's command holds no `--said`.
  - The no-comms tray sentence gives the `PTR` form.
  - The command table was not touched.
- `CHANGELOG.md`: one bullet, first under `## Unreleased`.

## Tests added or changed, and what each proves

`tests/test_answering.py`:
- `test_a_command_at_a_message_leaves_said_out` takes `comms:7654321`, `comms:12` and
  `comms:<this message>`. Each gives a command with no `--said`, and the clause is the
  message one.
- `test_a_command_at_any_other_pointer_keeps_said` takes a `page:`, a session moment (the
  shared made-up `SESSION`), an `https://` and a `file:` pointer. Each keeps ` --said SAID` and the `COPIED` sentence.
- `test_the_placeholder_pointer_says_when_said_goes_in`: the `PTR` form, character for character.
- `test_an_answer_at_any_other_pointer_tells_the_agent_said_and_copied` takes the same four
  pointers. The agent's message and the "marked answered already" fix keep `--said SAID`, and
  the text keeps the `COPIED` sentence.
- `test_a_reply_that_may_answer_several_questions_leaves_said_out`: `replied_text` at a comms
  reply.
- `test_the_printed_command_records_the_messages_words` runs the printed command.
  - Setup: a comms message whose words count (one quote and its ask). The test takes the
    command line from the agent's message, fills in TEXT and runs it through `cli.main`.
  - Result: `rule` records the ruling with the message's composed words, `said_from == "message"`.
- Changed tests:
  - The answered-mark test now asserts no `--said`, no `COPIED` and the new sentence.
  - The "marked answered already" test now pins the fix with no `--said`, and a reason that
    says `rule` copies the words.

`tests/test_asks.py`:
- The one-question reply test and the several-questions reply test now assert no `--said`, no
  `COPIED` and the new sentence.
- `test_a_mark_that_fails_gives_the_command_that_copies_the_reply` (renamed from
  `..._names_said_copied_unchanged`): a mark that fails at a comms reply gives a command with
  no `--said`, and its line ends with the message clause.
- `test_a_mark_that_fails_at_any_other_pointer_names_said_copied_unchanged` takes a `page:`, a
  session and an `https://` pointer, and calls `asks._written`, because `asks.replied` only
  ever has a comms pointer. Each keeps both.

`tests/test_page_answers.py`:
- The agent-kinds test now also covers own words on an item that is no question (`B1.M1`).
  - Commands: in the message they point at `comms:<this message>`, the receipt's points at
    `comms:<id>`, and none holds `--said`.
  - Text: the heading says `rule copies the words from this message`, and the message has no
    `SAID` at all.
- `test_the_command_takes_said_only_where_no_message_carries_the_words` calls
  `pageacts.command` for own words and for a correction.
  - Pointers: `comms:1004`, `comms:<this message>`, `page:`, a session moment, `https://`
    and `PTR`.
  - Result: each gives the exact `--said` part.
- `test_own_words_on_a_question_go_with_said_and_the_page_pointer`: an own-words answer on a
  question, sent from the page, still gives the agent `--said SAID --record page:rounds/...`
  and the `COPIED` sentence.
- The no-comms correction test now pins
  `--text TEXT [--said SAID unless PTR is comms:<digits>] --supersedes C1 --record PTR`.

`web/test/tray.test.mjs`:
- New test: "the page shows the command the server gives at PTR, for a correction and for own
  words".
  - `leadCommand` and the tray chip equal the server's `PTR` commands, as
    `test_page_answers.py` and `test_answering.py` pin them, for the same holder and items
    (`atlas/billing-export` C1 and Q4).
  - The literals are the same characters on both sides. No test reads the other side's
    source, so they match by pinning, not by a shared fixture.
- The existing no-comms chip assertion now carries the new form.

No test added waits on time, a process or a socket, so the five-times runs were not owed.

## Suites run (as an ordinary user, umask 022, `UV_PYTHON=3.12`)

| Suite | Result | Wall time |
|---|---|---|
| `test_answering.py`, `test_asks.py`, `test_page_answers.py` (`-n 4`) | 174 passed | 24.6 s |
| `npm test --workspace packages/rounds/web` | 153 passed, 0 failed | 0.5 s |
| whole `packages/rounds` suite (`-n 4`) | 9673 passed, 68 failed, 5 skipped | 1104.5 s |
| `-m browser`: `test_browser_answers.py`, `test_browser_acts.py` | 24 passed | 117.0 s |
| `-m browser`: `test_browser_page.py` | 92 passed | 197.5 s |
| `-m browser`: `test_browser_home_questions.py`, `test_browser_round.py` | 25 passed | 40.5 s |

The browser tests started here with `PLAYWRIGHT_BROWSERS_PATH` set to a folder of symlinks
named for build 1248, pointing at the installed 1243.

**The 68 failures:**
- All are in `tests/test_rule.py`, a file this build does not touch.
- They fail the same way on the untouched start commit: 68 failed and 99 passed with my
  changes stashed.
- Cause: the file's `run` helper calls
  `main(["rule", target, "--text", ..., "--record", ..., "Q1", ...])`, with the optional `ITEM`
  after the options. The argparse of this sandbox's Python 3.12 (required here by
  `UV_PYTHON=3.12`) does not take that, and answers `unrecognized arguments: Q1`.
- I judge it this sandbox's Python, not this build. If the lead's machines also see it, it
  belongs to whoever owns `test_rule.py`.

## Static checks

- `uv run --locked moxi-dev check --static`: exit 0. All steps pass: tags, refs, names, ruff,
  renames, release, pronouns, machine, times, reads.
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev alone (the known `_wmi`
  DEP001 in `packages/moxi-dev/tests/test_kit.py`). rounds' lint steps pass.

## The scan

`moxi publishing scan --ci --rev HEAD --from 79256da3b879 .` first refused three lines of my
tests, which used a made-up session pointer of my own (`session-pointer`, exit 3). They now use
`SESSION` from `tests/test_references.py`, the made-up session pointer that
`.residue-allow` already allows for that file and others. The fix was amended into the build commit, and the three
files were run again: 174 passed. The second scan's exit code and output are in the final
message, because it runs after this report is committed.

## A gap to report, not fixed

Two kinds of answer go to the lead in a message that rounds sends under its own send-only
name: a correction of a ruling, and words on an item that is no question. The command in
that message points at the message. comms counts no words from that name, so `rule` with that
pointer and a `--text` is refused. It was refused before this build too, because of `--said`.

I ran it in a throwaway test, which I then removed. The page sent a correction of C1, and the
message read as one whose author is no words sender. The receipt's command, with TEXT filled
in, answered:

```
COMMAND: moxi rounds rule atlas/billing-export --text TEXT --supersedes C1 --record comms:1001
EXIT 2
moxi rounds rule: a ruling given with --text is worded by whoever records it, and needs the
operator's words with it; comms message 1001 carries none that count: its author is not a
words sender
  fix: point --record at a message of relay-app or helper-relay that relays them, or point
  --record at the <session>@<UTC> moment when the operator typed them to you directly and give
  them in --said; ...
```

`relay-app` and `helper-relay` are the test kit's made-up sender names.

The smallest way out, as I read it:
- **The likely smallest fix:** the page already holds the operator's words with the act. Point
  the command at the act's own pointer, `page:rounds/<act>@<time>`, and give
  `--said SAID` as an own-words answer on a question already does. That needs the page to
  record a mark carrying the words for these two kinds, which it does not do today.
- **A fix in comms:** have comms count the words of a message from rounds' send-only name when
  they carry the page's quote. The rule "no shipped refusal names a private relay" and the
  sender list would both need a decision.

Neither was built. The message's sender, its pointer and what `rule` accepts are unchanged.

A second, older mismatch showed up in the same probe. Words on a decision item (`B1.M1`) sent
from the page give `moxi rounds rule <round> B1.M1 --text TEXT --record comms:<id>`, which `rule`
refuses: `'B1.M1' is nothing a ruling can be on`. This build changed only that command's
`--said` part.

## Decisions the design left open

- **Minor: where the one decision lives.** It is in `answering` (`from_message`), built on
  `pointers.shape`. `THIS_MESSAGE` moved its definition there, and `pageacts.THIS_MESSAGE` is
  the same object, so no caller changes. `pointers.py` is untouched, which keeps the 13-file
  list. It forecloses nothing; moving it into `pointers` later is a rename.
- **Minor: wording.** The sentence used where `COPIED` was is `rule copies the operator's words
  from the message`. It is joined with `;` where `COPIED` started a new sentence, and inside
  `unmarkable` it reads `with rule, which copies the operator's words from the message, or the
  mark taken back`.
- **Minor: the tray's correction command.** It still has no `rules` item. The server's
  correction command names the corrected ruling's item (`rule <holder> Q1 ... --supersedes C2`)
  when that ruling rules one, and the tray's `leadCommand` cannot know it. The two match only
  for a ruling that rules nothing, which is the case the tests pin. This was so before this
  build.

## Deploy steps

None: no config, no settings, no store migration.

## Before the local checks

- Owed on Windows and macOS: `tests/test_answering.py`, `tests/test_asks.py` and
  `tests/test_page_answers.py`.
- The page's screenshots are the lead's.
- The other builder changes `README.md` (the command table) and `CHANGELOG.md` (a bullet under
  `## Unreleased`). Both edits here are small, and they should merge with no conflict beyond
  the order of the two bullets.
- The `[--said SAID unless PTR is comms:<digits>]` text is a literal in both `answering.py` and
  `tray.ts`. The other builder's generic commands should carry the same characters.

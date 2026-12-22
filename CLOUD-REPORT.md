# Cloud report: the message tools write the operator's words (comms)

Start commit: `92a04127e1763ccb0327ab9317cceca6ec288f9a`. Branch:
`claude/cloud-rw-b4-message-tools-words`. Build commit: `ea7c6ed3b42dd725b5a256c6d7ca623d0f7331d7`.

## What the start commit already had

`words.py` (`validate`, `compose`, `parse`, `last_line`), the `words-line` refusal in
`sending._bodies` and `api.operator_words` were there, as the brief said. No writer existed:
nothing in the start commit already did this stage's work, and nothing there conflicted
with it.

## What I built, file by file (packages/comms unless noted)

- `src/moxi_comms/words.py`: `quotes(text)` turns a box's text into `Words`: each line
  that has something besides spaces (`envelope.lines`), kept exactly as typed, through
  `validate`. It returns None when nothing fits. `too_long(text)` says whether a text is
  over 8 such lines or 1,800 characters. The module docstring says who writes the line.
  There is no second validator: `quotes` calls `validate`.
- `src/moxi_comms/sending.py`, `_bodies`: reads `args.words` and `args.asked` (with
  `getattr`, so the command's argparse namespace, `send_as` and `send_under` carry
  neither). The typed-line refusal (`words-line`) runs first, on text and tail as
  before. Then `words.validate` + `words.compose`, refused with the new code
  `words-shape` and a text that says what is wrong (the `WordsRefused` text) and how to
  fix it. The line goes after the questions tail. The body cap counts the whole body.
  A body that is only the line (empty text) is allowed.
- `src/moxi_comms/api/__init__.py`: `send` and `check` take `words=None` and
  `asked=None` as keywords and pass them on through `_run`. The docstring is updated.
  `operator_words`' `why` for a verified operator message with no words line whose text
  is too long (`words.too_long`) now says that "a message of this length carries none".
  The other `why` texts are unchanged.
- `src/moxi_comms/connector/tools.py`: `send`'s schema gains `words` (array of strings,
  minItems 1, maxItems 8) and `asked` (string), passed down through `_send_tracked` and
  `_send` into the args namespace. `send_and_wait` is unchanged and has neither input.
  `send`'s description gives the exact-words rule, "use send, not send_and_wait" for a
  relay, "asked without words is refused", and "Relay one decision per send where you
  can".
- `src/moxi_comms/mcp/tools.py`: `send` and `reply` gain `words` and `asked` in
  `INPUTS`, in the typed functions and in `_args`. Both descriptions carry the rule.
- `src/moxi_comms/pageacts.py`: `_act`, shared by check and send, passes
  `words=list(words.quotes(text).said)` or None. No `asked`. The text still goes as the
  message's text (see decisions). The docstring is updated.
- `src/moxi_comms/cli.py`: `send` and `reply` get a `TEXT_HELP` on their `text`
  positional. It says the text never carries the operator's words and that a relay uses
  the session comms tool's structured words field. No option was added.
- `src/moxi_comms/module.py`: the interface comment says interface 8 also includes the
  `words` and `asked` keywords. No new interface number.
- `README.md`: in "The operator's words in a message", the "no command, tool or page"
  sentence is replaced by a list of who writes the line, and a statement that the
  commands don't and why. No other copy of that sentence was found in docs, docstrings or
  settings.
- `CHANGELOG.md`: a new first bullet under Unreleased. **The older unreleased bullet
  still says "No command, tool or page writes the line in this version."** I left it
  as it is, per CONTRIBUTING ("Change no line you didn't add"); the lead may want to
  reconcile it at release.
- `packages/moxi-dev/renames.tsv`: two `keep` rows for my test_api.py lines that compare
  against the outcome `"refused"`, at their sorted places.

## Tests added or changed, and what each proves

- `tests/test_connector_tools.py`: `send` takes `words`/`asked` with the schema bounds,
  and `send_and_wait` takes neither. The descriptions state the exact-words rule and
  `send_and_wait`'s says nothing about words. `send` carries `SAID` (embedded double
  quotes, an emoji, Cyrillic/CJK/Ω outside cp1252) and `ASKED`, read back exactly through
  `operator_words` from the connector's standing name. `asked` alone, an empty quote, a
  line break and 9 quotes are refused `words-shape` with nothing posted. Prose ending in a
  words line is refused `words-line` by both `send` and `send_and_wait`.
- `tests/test_mcp_tools.py`: the schemas pin the new properties (the existing pin is
  updated). The signatures carry them. Both descriptions state the rule. Session `send`
  and `reply` from a standing name listed in `[words] from` read back `SAID`/`ASKED`
  exactly through `operator_words`. With `ask` and `see` (and a provider with no target),
  the body is text, `Question:`, `See:`, then the words line last. Bad words are refused
  `words-shape` and typed lines `words-line`, for both tools. The 16,000 cap counts the
  text plus its words line: the same text sends without words and is refused with them.
- `tests/test_cli.py`: `send` and `reply` have no option or dest about words. Their help
  points a relay at the tool's structured words field. Prose ending in a words line is
  refused for send and reply.
- `tests/test_api.py`: `api.check` answers would-send and posts nothing, then `api.send`
  carries the words, read back exactly. Seven bad inputs (asked alone, [], a bare string,
  a blank quote, a line break, 9 quotes, 1,801 characters) are refused `words-shape` by
  both send and check. A typed line plus structured words is refused `words-line`. A
  message of only the words line goes and reads back. The signature pin is updated.
- `tests/test_page_acts.py`: for one line, several lines with empty and blank lines and
  `\r\n`, nine lines, and 1,801 characters, check posts nothing and send posts. Both
  pass exactly the expected quotes to the verb (seen by a spy on `api.check` and
  `api.send`) and no `asked`. `operator_words` reads them back exactly, and for the last
  two the message has no words and its `why` says "a message of this length carries
  none". A unit test covers `quotes` and `too_long` on blank text. The existing test
  that pinned the posted text now expects the words line.
- `tests/test_send_check.py`: a `words-shape` row (the words are put on the verb's
  arguments by wrapping `cli.sending.run`, since the command can't carry them). The
  `_bodies` site count goes from 2 to 3, and the code table gains `words-shape`.
- `tests/test_asks.py`, `tests/test_mcp_tools.py`: the size pin of the session tool list
  goes from 7,000 to 7,800 characters (see decisions). The asks test's
  "ask, asks, see and on work as in send" phrase is kept as it was.
- `tests/test_browser_page.py`, `tests/test_browser_send_block.py`: the posted text a
  page send stores now ends in the words line.

No test runs a shell, writes a file for a command, or uses a platform path. Strings with
`\n`/`\r\n` are Python literals, and the sources are UTF-8. **The Windows and macOS runs of
these files are owed by the lead.**

## Suites run (sandbox, Linux, Python 3.12, as user `builder`)

- comms, whole suite (`-n 4`): **6600 passed, 6 failed, 54 skipped, 8m12s**. The 6
  failures are all the sandbox's (below).
- comms touched files, after the last change: 747 passed, 2 skipped, 77s.
- comms browser tier (`-m browser`, `-n 2`): the pinned Playwright wants
  chromium_headless_shell-1248 and only 1243 is installed, so at first 112 errored and 1
  passed. With a sandbox-only symlink 1248 → 1243 (nothing in the repo changed): 110
  passed and 3 failed. The 3 pinned the page's posted text and are updated. Rerun:
  3 passed.
- moxi-dev whole suite (I touched renames.tsv): 2724 passed, 17 skipped, 1m33s.
- Five runs under `-n 2` of the new and changed words tests (they use the rig daemon's
  socket): 68 passed each time (14.5s, 15.6s, 14.2s, 13.6s, 14.6s).

### Failures and their causes (none mine)

- `test_claim_server.py::test_a_claim_socket_outside_comms_runtime_dir_is_never_asked`
  [mock, local] and
  `test_claim_adapters.py::test_the_codex_adapter_listens_on_the_wrappers_socket_rooted_at_the_host`
  [mock, local]: the sandbox user's umask makes tmp dirs mode 775 and serve refuses them.
  They fail the same way at the start commit.
- `test_mcp_launch.py::test_the_contributor_and_listener_import_light`: an import-time
  bound (about 20ms against 10ms here). It fails at the start commit too.
- `test_page_messages.py::test_no_connection_stays_open_after_the_read_answers`: psutil
  `AccessDenied` reading open files under the `-n 4` full run. It passes alone on this
  branch (29/29 for the file).

## Static checks

- `moxi-dev check --static`: exit 0. tags, refs, names, ruff, renames, release, pronouns,
  machine, times and reads all pass. The first run failed renames on my two test_api.py
  lines; the `keep` rows fixed that.
- `moxi-dev check --only lint`: exit 1, on moxi-dev's own `tests/test_kit.py:868`
  (deptry DEP001 `_wmi`), a file I didn't touch. The brief names `_wmi` as this
  sandbox's breakage. comms' lint passes.

## The scan

`moxi publishing scan --ci --rev HEAD --from 92a04127e1763ccb0327ab9317cceca6ec288f9a .`

- First run, over the first version of both commits: **exit 3**, one hit:
  `09c8060a27b6 message line 25, session-link: Claude-Session: <the session's link>`. It
  was the session-link trailer I had put in the build commit's message, which comms'
  CONTRIBUTING also says to leave out. I removed that one line from the message; the
  tree is unchanged. The build commit became `ea7c6ed3b42d`, and the report commit was
  rebuilt on it.
- Rerun over the final commits: **exit 0**, no hits, no output.
- My own read of `git diff 92a04127..HEAD`: no home path, machine name, user name, email,
  token or key. The sandbox's test user `builder` is named only in this report.

## Decisions the design left open

1. **The session tool list's size bound (major, but forecloses nothing).** Before this
   change the list was 6,952 characters against a 7,000 pin, with taught text slightly
   more. Two inputs on two tools and the rule in both descriptions can't fit in 48
   characters. I kept the texts short: the rule as one sentence, short schema
   descriptions. Then I raised both pins (`test_mcp_tools`, `test_asks`) to 7,800. The
   list measures 7,530 untaught and 7,778 taught: about 200 more tokens in every Codex
   thread. Raising the pin is a cost the design didn't name, so the lead may prefer to
   cut elsewhere and keep a lower bound.
2. **The page sends the text as prose and as quotes (minor).** The box's text stays the
   message's text, and the words line follows it, so the reader and the page's message
   list show the prose as before. The alternative was a words-only body, which would show
   the JSON line in place of the text. The cost is the operator's text appearing twice in
   the body (at most 1,800 characters more, well under the cap).
3. **Where the words are validated (minor).** The writers pass the raw inputs on the args
   namespace, and `_bodies` validates them with `words.validate` once, for every path and
   for `--check` alike, so check and send refuse in the same place. The design said
   writers pass "the validated object". The effect is the same, with one validation call
   in one place.
4. **The connector's description says "the user" (minor).** The connector's other texts
   call the person "the user", which is how the app's model knows them, so the relay rule
   there says "the user". The session tools say "the operator", as theirs already did.
5. **The new refusal code is `words-shape`**, named like `ask-shape` beside it.
6. **The `operator_words` `why` for a long operator message** is given whenever a verified
   operator message without a words line is too long to carry one. That includes one sent
   by the command, which never carries words; there it is still true.

## Deploy steps

None: no settings, config or store migration. The connector app picks up the new schema
when it reloads its tool list.

## For the lead before the local checks

- Windows and macOS runs of the touched test files are owed.
- The browser tier needs a Chromium matching the pinned Playwright; here it ran on a
  symlinked older build.
- The older CHANGELOG bullet ("No command, tool or page writes the line in this
  version") is left as it was, as CONTRIBUTING requires.

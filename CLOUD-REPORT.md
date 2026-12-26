effort: high

# Cloud report: comms message file, operator's stamp, whoami

## Start

- Start commit: `5ee33fdc00e7f2de0c0e8e9967fb01808620623d` ("comms: a chat's send with the
  user's words goes into the agent's running turn").
- Branch: `claude/cloud-steer-b4-message-file`. Build commit
  `083389b354c84fcbbda77882fe3b7e1fb0bde45b`, then this report.

## What was built, file by file

All in `packages/comms`.

- `src/moxi_comms/message_file.py` (new). This is the message file's format and its
  reader.
  - `MARK` is the fixed string: `"q" 'a' `b` $HOME %PATH% !x! ^ \ é “” ж 😀`.
  - `EXAMPLE`/`example()` is the example the help prints. `HOW_TO_WRITE` is the advice
    the changed-mark refusal gives.
  - `read(path, cwd=)` gives a `MessageFile(text, said, asked)` or raises
    `FileRefused(code, why)`. It refuses each of these:
    - standard input (`-`) or an empty path;
    - no file;
    - a folder, pipe or device: it opens with `O_NONBLOCK` and checks that `fstat` shows
      a regular file;
    - a file it can't read;
    - over 64 KiB;
    - not UTF-8 (a BOM is allowed and dropped);
    - not JSON (it gives the line and column), or JSON that isn't an object;
    - a key given twice, or a key it doesn't know (it names the allowed keys, never the
      key itself);
    - U+FFFD or a lone surrogate anywhere;
    - a value of the wrong type;
    - no mark, or a changed mark (the refusal says how to write the file);
    - neither `text` nor `said`.
  - No reason it gives quotes the file.
- `src/moxi_comms/claimhold.py`: the one sender verdict.
  - `sender_verdict(env)` gives `Verdict(lane, refused, path, answer, held, user_id,
    stamp_ignored)`. It checks in the order the send checked before:
    1. outside the runtime;
    2. a claim socket: `claim_sender`, then `token_refusal`;
    3. the operator's stamp: `operator_from_env`, then "inside a session";
    4. the stamp that names an identity.
  - `Refused` has an exit code for each end. The refusal texts are today's, as
    constants. `STAMP_IGNORED` is the new "Sent as / Withdrawn as" line.
  - `unsent()` strips "nothing was sent" for whoami.
  - `whoami()` is rewritten on the verdict: `<name> (bound)` and `session <id>`, plus
    the stamp-ignored line; `operator`, or the credential's reason; otherwise what it
    found and the send's reason, with the send's exit code.
- `src/moxi_comms/sending.py`.
  - `_send` and `_delete` now take `claimhold.sender_verdict` in place of their own
    copies of the order. The old `_claim_sender`, `_claim_token` and `_stamped_identity`
    bodies moved to claimhold, and the texts are unchanged.
  - `operator_token()` reads the operator's credential where send read it, for send,
    remove and whoami.
  - `_words_note()` imports `api._words_refusal` and `api._tier_at` when it is called.
    It gives `WORDS_NOTE` or None, and is None when the config or the history can't be
    read. `SendPlan.words_note` is printed last by `_say_notes`.
  - The "Sent as" line comes after a successful send, and "Withdrawn as" after a
    remove, when the stamp was ignored.
- `src/moxi_comms/cli.py`.
  - Send and reply take an optional `text` and `--message-file FILE`.
    - `--as` refuses the file.
    - Both, or neither, is a usage error.
    - A refused file gives exit 2, and the log has only the refusal's code.
  - `_render_words` prints `said:` and `asked:` read back from the record by message id.
    It uses JSON escapes when the output's encoding can't write a character. A failed
    read-back is one line, and the send keeps its exit code.
  - `--check` prints the file's words after the send's own lines.
  - The help epilog has the example and a bash/zsh here-document on both verbs
    (`_ExampleHelpFormatter`). `_exact_help` writes an ASCII-escaped example where the
    terminal can't write the mark.
  - `_text_after_flags` keeps `send NAME --check "text"` working. argparse leaves an
    optional positional empty in its first run of positionals, so without it, text
    after a flag was an unknown argument.
  - `TEXT_HELP` points to the file. The whoami help line is new, and so is the synopsis
    line.
- `src/moxi_comms/adapters/session.py`: `"MOXI_COMMS_OPERATOR"` added to
  `INHERITED_COMMS_ENV`, with a comment. Nothing else changed.
- `src/moxi_comms/module.py`: `MOXI_COMMS_OPERATOR` added to `SESSION_ENV` in sorted
  order, and its comment rewritten. It stays in `INTERNAL_ENV`. Nothing else changed.
- `src/moxi_comms/context.py`: the shell agents' start text gains one sentence about
  `--message-file`. The tools form (`TOOLS_BLOCK`) is unchanged to the character. The
  docstring now says eight sentences.
- Module texts: `words.py`, `sending.py` (`_bodies`), `sender.py` (the trigger comment,
  and a stale `cli._claim_sender` reference), `claimhold.py`, and the `cli.py` synopsis.
- `README.md`:
  - "The operator's words in a message" now describes the file.
  - The whoami row.
  - The operator's terminal and its stamp, in the "Two words" paragraph.
- `docs/configuration.md`: `MOXI_COMMS_OPERATOR`.
- `docs/security.md`: the operator's lane and the message file.
- `docs/protocol.md`: `[interrupt]`, which a file never writes.
- `CHANGELOG.md`: three new bullets at the top of Unreleased (whoami, stamp, file).

Source files the brief didn't name:

- `context.py`: where the start text lives.
- `sender.py`: the brief named it for its texts; only comments and docstrings changed.

`api/__init__.py` is untouched.

## Tests

New files:

- `tests/test_message_file.py` (91 tests).
  - The mark character for character, and the example reading back as the mark.
  - The help of both verbs, with the example and the writing advice. On an ASCII
    terminal the help escapes the mark.
  - The record holds the file's words exactly. This runs for the three strings
    (`He said "no", it's $5 & up`; backticks, `%PATH%`, `C:\new\table`, `!x!`, `^`;
    `naïve “curly” Привет 日本語 😀`), each with and without a BOM and with LF and CRLF,
    on the mock and local backends.
  - `said` alone; `text` alone carries no words line.
  - No `[interrupt]`.
  - Reply takes the file.
  - `--check` judges the file and sends nothing.
  - `--as` refuses the file.
  - A words line in the file's text is refused, and so are bad words, as the tools
    refuse them.
  - A cp1252 terminal gets JSON escapes.
  - A failed read-back is one line, and the send keeps its exit code.
  - Every refusal kind on send and reply: exit 2, nothing in the record, and no piece of
    the file in the output or the logs.
  - `-` and the null device are refused; text and file together, or neither, are
    refused.
  - Output without the file is unchanged, and text after a flag is still the text.
- `tests/test_message_file_shells.py` (24 tests).
  - The file as bash and zsh write it: a quoted here-document must be exact; an unquoted
    one is exact or refused.
  - The PowerShell writers (`Set-Content`, `-Encoding utf8`, `Out-File`, `>`) are exact
    or refused. These skip here: there is no `pwsh`.
  - A spoiled mark is always refused.
- `tests/test_words_note.py` (11 tests). The NOTE:
  - with an agent's words, on the send and on `--check`;
  - with a name in `[words] from` that doesn't stand;
  - by the tools, for an agent.
  - No NOTE:
    - for a standing relay, by the command and by the tools;
    - for the connector's name;
    - in the operator's terminal;
    - when the history can't be read;
    - without words.
  - The reader's test is imported only when it is asked.
- `tests/test_operator_stamp.py` (27 tests).
  - Each wrapper's environment drops the stamp: claude, codex, opencode, pi, acp and
    terminal. Also `session_env()` and `INHERITED_COMMS_ENV`.
  - Send, reply and remove inside a session whose holder answers go out as the agent,
    with the one more line; without the stamp there is no extra line.
  - Five cases that can't be proven, each on send, reply and remove, are refused with
    nothing sent: a name variable beside the stamp, no claim socket, a holder that
    doesn't answer, a holder that is gone (the dead adapter's file), and a holder that
    says the process isn't in its session.
  - A whoami-vs-send table of 11 cases: the same verdict and the same exit code.
  - whoami and send share one check.
  - whoami prints the session line when bound, and the credential reason when offline.

Red at the start commit:

- With only these four new files copied onto the start tree, three fail to import:
  `moxi_comms.message_file` doesn't exist.
- `test_operator_stamp.py` has 25 failing and 2 passing. The two that pass are the
  `bound` row of the whoami table, whose output is today's, and the test that sends
  without the stamp say nothing more. Both are guards on unchanged behaviour.
- Copying `message_file.py` onto the start tree as well gives 128 failed, 9 passed and
  16 skipped. All 9 that pass are expected:
  - module-only tests of the mark and example, which pass only because the module was
    copied in;
  - the unchanged-output guards;
  - the no-NOTE cases.

Tests whose claim changed:

- `test_authority.py::test_the_context_block_carries_the_amended_exception`,
  `test_hygiene.py::test_context_block_stays_short_and_discord_free` and
  `test_reply_enforcement.py::test_the_quiet_rule_is_the_director_line_and_the_block_has_no_speaker_sentence`:
  the start text has 8 sentences, not 7.
- `test_posture_intent.py::test_the_block_is_exact_and_names_no_cap`: the pinned block
  has the new sentence, and the count is 8. The three tests that build on `BLOCK` follow
  from that.
- `test_surface.py`: the start text is pinned with the new sentence, and the count is 8.
- `test_comms_path_line.py`: the three start-text hashes are recomputed.
- `test_mcp_launch.py::test_the_stamps_are_comms_session_and_internal_variables`:
  `SESSION_ENV` is the tools' stamps plus `MOXI_COMMS_OPERATOR`.
- `test_send_rule.py::test_a_named_offline_claim_is_refused`: whoami on an offline claim
  now exits 75 and says it holds no posting credential, as the send does. Before, it
  exited 0.
- `test_claim_send.py::test_the_operators_lane_is_refused_inside_a_session`: inside a
  session whose holder answers, the send now goes out as the agent, with the
  "Sent as" line. The half with no claim socket is still refused.
- `test_cli.py::test_send_and_reply_take_no_operator_words_and_point_a_relay_at_the_tool`:
  the help now names the message file beside the tool. It still checks that no words
  option exists.
- `test_send_check.py`:
  - the guarded site `token_refusal` is now `claimhold.token_refusal`;
  - a refusal site is found by `return Refused(...)`;
  - the row anchors follow the moved code.

  Every refusal row is still checked.

No test was taken out, loosened or skipped.

## Suites

- Full comms suite: `uv run --locked --all-packages pytest -q -n 4` from
  `packages/comms`, in 17 parts of 12 files each. Final run: **7644 passed, 71 skipped,
  0 failed**, about 559 s of part time in all.
- The first full run found 15 failures, in four groups:
  - 4 tests that pin the start text's sentence count, and the pinned block.
  - The module contract (check 8), in 2 tests: `os.open` took its flags from a variable,
    which the contract reads as a write. The flags are now written in the call
    (read-only).
  - A real regression, in 1 + 6 tests: with `text` optional, `send NAME --check "text"`
    left the text as an unknown argument. `_text_after_flags` fixed it, and a
    side-by-side comparison of 14 argument lists gave the same result as before, except
    for the intended `--message-file` case. `test_the_text_still_goes_after_a_flag`
    covers it.
  - The 4 `test_posture_intent` block pins.

  All were fixed before the final run.
- Five runs under `-n 2` of the socket and process tests (`test_operator_stamp`,
  `test_message_file_shells`, `test_claim_send`, `test_message_file`, `test_words_note`,
  `test_send_rule`):

  | run | exit | time | result |
  |---|---|---|---|
  | 1 | 0 | 32 s | 245 passed, 20 skipped |
  | 2 | 0 | 34 s | 245 passed, 20 skipped |
  | 3 | 0 | 34 s | 245 passed, 20 skipped |
  | 4 | 0 | 32 s | 245 passed, 20 skipped |
  | 5 | 0 | 32 s | 245 passed, 20 skipped |

  The 20 skips are the PowerShell rows and the suite's own.

- From the repo root:
  - `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff,
    release, pronouns, machine, times, reads and starts all pass).
  - `uv run --locked moxi-dev check --only lint`: comms lint passes. The one failure is
    the known sandbox finding, deptry's `_wmi` in moxi-dev's `tests/test_kit.py`.
- Skips here: the PowerShell rows (no `pwsh` in the sandbox). The other skips are the
  suite's own (system bus, newer git, platform).

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
5ee33fdc00e7f2de0c0e8e9967fb01808620623d .`, run on the build commit
(`083389b354c84fcbbda77882fe3b7e1fb0bde45b`): exit 0, no findings, and no output but uv's
two notices that its TLS settings are deprecated. It is run again on this report's commit
before the push.

I read the diff myself for a home path, machine name, user name, token or key, and
found none. The only `$HOME` is the literal in the mark and the tests.

## Choices

- **The operator's credential is read in send's own place** (`operator_token`), not
  inside `sender_verdict`, and whoami calls the same helper. This keeps the order of
  today's refusals: a credential fault comes after every identity check.
  - Minor; forecloses nothing.
- **whoami prints today's no-socket line only for no identity**, before the reason. The
  other refused cases print the reason alone, without "nothing was sent".
  - Minor; forecloses nothing.
- **Where the "Sent as" line goes.** It comes after the sent and open-thread lines and
  before any NOTE. It doesn't print on `--check`, because nothing is sent.
  - Minor; forecloses nothing.
- **The stamp beside an unproven holder** is refused with today's operator-in-session
  text, not a new one.
  - Minor; forecloses nothing.
- **whoami on an offline claim now exits 75**, the send's code. Before, it exited 0.
  This follows "with the send's exit code".
  - Major for any script that reads whoami's exit code; forecloses nothing.
- **The text is optional on send and reply**, so argparse's usage line shows `[text]`.
  A send with neither text nor file gets its own usage message. An empty `text` beside
  `said` is sent as an empty text.
  - Minor; forecloses nothing.
- **The NOTE's tier comes from the binding history at the send's clock**
  (`_tier_at(name, stamp(ctx.clock()))`), as the reader would see it at that moment.
  - Minor; forecloses nothing.
- **The help example is in an epilog** with a formatter that keeps its lines as they
  are. argparse's `%` formatting would break `%PATH%` in a help string.
  - Minor; forecloses nothing.
- **The comms API interface number was not raised**: no API name changed.
  - Minor; forecloses nothing.
- **`claimhold.__all__` is now one name per line**, sorted, to take the new names.
  - Minor; forecloses nothing.

## Deploy

- Nothing to migrate.
- After the release, sessions started before it still carry `MOXI_COMMS_OPERATOR` if
  their launch had it. Restart those sessions, or wait for their next start, for the
  scrub to apply.
- The daemon needs no restart for the message file; the CLI reads the file itself.

## Notes for the lead

- A launch whose composition stamps `MOXI_COMMS_OPERATOR` straight into a harness that
  isn't started through a comms wrapper would keep it. The launcher's scrub runs before
  the composition's own env. This isn't verified here.
- The PowerShell writers are tested only where `pwsh` exists. Here they all skip, so the
  Windows encodings are proven by the code path, not by a run.
- `_text_after_flags` patches the send/reply subparsers' `parse_known_args`. It runs
  only when the text is still unset and something is left over.

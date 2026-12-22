effort: high

# Report: Grok over ACP gets files named with @ as plain text

Start commit: 521877ea56c48fec7ef0985555e4f3dfd814d24e (on origin/ci/queue-521877ea56c4-782).
Branch: claude/cloud-acp-b33-attached-names-host. Build commit: one commit, packages/turns only.

The start commit had none of this already. It had the core's `moxi.mentions` and the
launcher's `brief_text` as a caller, and turns had no caller. Everything below is new.

## What was built, file by file

- `packages/turns/src/moxi_turns/acp/profiles.py`: new `Profile.mentions: str | None = None`.
  It names the harness whose reading of `@` names (a key of `moxi.mentions.FINDERS`) the
  host applies. None sends every text as it is.
- `packages/turns/src/moxi_turns/acp/grok.py`: sets `mentions="grok"`. Removes
  `ATTACHMENT_NOTE`, its use in `launch_notes`, the doctor's `attachments` note, and its
  `__all__` entry. `PROMPTS_OFF_GAP` and every refusal stay unchanged.
- `packages/turns/src/moxi_turns/acp/host.py`:
  - imports `moxi.mentions` in a `try`/`except ImportError` that sets it to None. This is
    how `moxi_turns.code` handles a core that lacks `moxi.code`.
  - new `AcpHost._plain(text)`: `mentions.plain(text, profile.mentions, lookup)`, where the
    lookup is `mentions.on_disk(self.cwd, home=paths.home(self.env))`. If that lookup raises,
    the name counts as `"file"`.
  - `_prompt_texts` takes a keyword-only `plain`. It is applied to every text except one
    typed on the page (`by == "page"`), and to every context piece, before the leading slash
    is checked. It is applied again over the `Message from NAME:` line when that line is
    added. `_send_prompt` (deliveries, the stop handler's reason, held and inline context,
    the first prompt's start context and instructions) and `append` (steers) both pass
    `self._plain`.
- `packages/turns/README.md`: the paragraph that said a file named with `@` is still
  attached now says what the host does. The terminal host's Limits line "attached by
  Grok, as over ACP" loses ", as over ACP", because that comparison is no longer true.
- `packages/turns/CHANGELOG.md`: one bullet at the top of Unreleased.
- `packages/turns/tests/test_acp_at_names.py`: new, described below.

No version number and no `>=` floor changed. **The next release must raise turns' floor
on `moxi` to the core version that ships `moxi.mentions`.** That module is in the core's
Unreleased section, and turns still requires `moxi>=0.1.15`.

## Tests added (tests/test_acp_at_names.py, 30 cases, Grok's profile on fake_acp_agent.py)

The session folder holds a file `notes.txt` and a folder `src`.

- `test_a_delivery_naming_a_file_in_its_cwd_reaches_grok_plain[comms|None]`: the sent
  prompt equals `moxi.mentions.plain(text, "grok", on_disk(cwd))`, which is
  "read `@notes.txt` and `@notes.txt:3` now", and `attached` finds nothing in it.
- `test_a_delivery_naming_no_file_in_its_cwd_reaches_grok_unchanged[...]`: `@missing.txt`,
  `me@notes.txt` (an address), `@src` (a folder: Grok's row in the core's table attaches
  only files) and a text with no name all go byte for byte. A slash text gets only the
  existing `Message from` line.
- `test_a_steer_naming_a_file_in_its_cwd_reaches_grok_plain`, `..._no_file_..._unchanged[...]`,
  and `test_a_steer_that_starts_with_a_slash_keeps_its_line_and_is_plain`: the same rules
  for `_x.ai/interject`.
- `test_a_first_turns_start_context_and_instructions_reach_grok_plain`: on a resume, the
  start context and instructions on the first prompt go plain, by the core's function.
- `test_words_typed_on_the_page_reach_grok_as_typed[...]`,
  `test_a_steer_typed_on_the_page_reaches_grok_as_typed`, and
  `test_the_page_keeps_its_words_while_the_first_turns_context_goes_plain`: the page's words
  go byte for byte, `@notes.txt` included, while Moxi's context beside them goes plain.
- `test_grok_is_the_only_shipped_profile_with_a_reading_and_it_is_the_cores`: among shipped
  profiles only `grok` names a reading, and that reading is a key of `FINDERS`.
- `test_another_harness_gets_every_text_unchanged`: the generic test profile, with a steer
  and first-prompt context added, gets the delivery, the context and the steer unchanged.
- `test_a_lookup_that_fails_counts_each_name_as_a_file_and_the_text_goes`: a lookup that
  raises `OSError` stops nothing.
- `test_a_cwd_that_cannot_be_read_stops_no_delivery`: the session folder is set to mode 0
  after start. The test is skipped for root and on Windows; it ran here as an ordinary user.
- `test_a_core_without_the_reading_sends_each_text_as_given`: with `mentions` None, every
  text goes as given.
- `test_the_launch_says_nothing_of_attached_files`, `test_the_doctor_says_nothing_of_attached_files`
  (through `doctor._acp_rows`) and `test_the_readme_says_the_page_alone_sends_a_named_file_to_grok`.

**What is sent when the folder can't be read.** Each `@` name counts as a file. The core
then tries backticks, then quotes, and checks whether the result would still attach. With
every name counting as a file, both still attach, so the core drops the `@`:
`read @missing.txt` goes as `read missing.txt`. An address (`me@x.org`) is not a Grok name
and goes unchanged. The delivery itself is answered normally.

No test that pinned the old line existed in turns (grep for `ATTACHMENT_NOTE`, "still
attached" and `attachments` found none). The tests that pin `PROMPTS_OFF_GAP` ("attached
without a tool call") stay, because that refusal stays.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- packages/turns, whole suite, `pytest -q -n 4`, run twice (the second after the last code
  change): **6296 passed, 17 skipped, 0 failed**, 320 s and 290 s. The 4 warnings are
  `PytestUnhandledThreadExceptionWarning` from the reader thread in existing copilot and
  muse tests; they come from neither my files nor my change. The browser tier is deselected
  by turns' own addopts. PLAYWRIGHT_BROWSERS_PATH pointed at a symlink folder for build 1248.
- Five runs of the new file under `-n 2` after the last change: 30 passed in 22.6, 4.9,
  21.9, 4.6 and 4.8 s. Ten more runs with `--durations` were all 3.7 to 4.9 s, with no test
  over 0.35 s, so the two slow wall times were worker start-up in this sandbox, not a test
  waiting.
- `uv run --locked moxi-dev check --static`: exit 0. Every step passed: tags, refs, names,
  ruff, renames, release, pronouns, machine, times, reads. The first run found two things
  in my files, both fixed before the commit: MX3 on test names that said "folder", and the
  renames step on a direct `"HOME"` read, now `moxi.paths.home(env)`.
- `uv run --locked moxi-dev check --only lint`: exit 1, from the known deptry `_wmi`
  finding in packages/moxi-dev/tests/test_kit.py alone. All import contracts were kept, and
  turns' deptry was clean.

## Live runs owed (none can be done here)

On Linux, macOS and Windows, each with a real Grok Build (tested 1.0.116) over ACP
(`moxi-turns-acp-host`, harness `grok`), signed in, in a folder holding `notes.txt`:

1. Deliver "read @notes.txt" from another session or comms. Grok's transcript shows the
   text with `` `@notes.txt` `` and no attached file block or header. Repeat with
   `@notes.txt:3`.
2. Start a turn, then steer "look at @notes.txt" from another agent. No attachment.
3. Resume a session with instructions naming `@notes.txt`. The first prompt's context
   attaches nothing.
4. Type "read @notes.txt" on the Sessions page. Grok does attach it, as before.
5. `@missing.txt`, `@src` (a folder) and `me@notes.txt` behave in Grok as the core's table
   says, so neither the text nor an attachment changes.
6. The launch's stderr and `moxi doctor turns` show no line about attached files.

## Decisions the design left open

- **Minor: a profile field, not a check on the name.** The reading is chosen by a new
  `Profile.mentions` field rather than by matching `profile.name` against `FINDERS`.
  Otherwise a profile registered under the name `claude` would get Claude's reading over
  ACP, which nothing shows yet. This forecloses nothing: Claude's ACP reading is one field
  value away once a live run shows it.
- **Minor: a failed lookup counts the name as a file**, so the text is written plain
  rather than sent with an attachment risk. The core's own `on_disk` already treats a name
  it can't inspect this way; the wrapper does the same for any other error. The core's
  `plain` call itself is not wrapped.
- **Minor: a core without `moxi.mentions` sends each text as given**, and nothing says so,
  which is how `moxi_turns.code` handles an old core. The release's floor raise closes this.
- **Minor: Grok's `rules`** (start context and instructions on a new session's `_meta`) are
  not rewritten. They are not a message, and nothing shows that Grok attaches files from
  them.
- **Minor: the stop handler's reason** goes through the same path as a delivery
  (`by=None`), so it is written plain too.
- Home for `~/` names is `moxi.paths.home(self.env)`, the agent's environment, and None
  when nothing places a home.

## What still keeps prompts-off from Grok

`prompts_off_proved` and every refusal are unchanged, `PROMPTS_OFF_GAP` included. What now
stands in the way:

1. Words typed on the Sessions page still reach Grok as typed, so a file named there with
   `@` is attached without a tool call, and no guard judges that.
2. The live runs above on the three systems are still owed.
3. Rules sent in `_meta` are not rewritten, as noted above.

## Lines this build left alone, for the lead

- `packages/launcher/README.md` line 519: "because a file named with `@` in a message is
  attached without a tool call, so no guard judges it". This is the launcher's statement of
  the prompts-off reason and is still true of the page's words. Left as is.
- `packages/turns/README.md` around line 422 states the same prompts-off reason. Left as
  is, because `PROMPTS_OFF_GAP` stays.
- `packages/turns/README.md` Limits of the terminal host now reads "A file named with `@`
  in a message is attached by Grok." That host is not changed by this build.

## Deploy steps

None: no config key, setting or store change. The release must raise turns' `moxi` floor.

## Before the local checks

- The `_wmi` deptry finding is the only lint failure, and it is not from this build.
- Other open builds touch `acp/host.py`, `acp/profiles.py` and turns' README. This build
  adds 3 lines to profiles.py (after `launch_notes`), about 35 to host.py (imports,
  `_prompt_texts`, `_plain` before `_send_blocks`, and the call in `append`), and replaces
  one README paragraph.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 521877ea56c48fec7ef0985555e4f3dfd814d24e .`
exit 0, no findings printed (only uv's build lines). It ran over both commits and was run
again after this section was added. I also read `git diff 521877ea5..HEAD` myself: no home
path, machine name, user name, token or key, and no session link in either commit message.

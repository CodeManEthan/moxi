effort: high

# Report: sessions interface 19, a subagent's end as a hook reads it

Start commit: 1277d0a4f7de802afa78225ad91c4b5a82478cde. Branch:
`claude/cloud-hr-b5-subagent-end-reads`. Build commit: the one before this report's
commit. It changes 14 files, all in packages/sessions: the 14 the brief names.

None of this was in the start commit. `_claude_ends` decoded both forms inline, there was
no public read, and `sidecar_labels` did not read `pluginSteered`. Everything below was
built here.

## What was built, file by file

- `src/moxi_sessions/catalog.py`
  - `_notice(notice)`, a new private helper. It returns `(task_id, tool_use_id, status,
    interim)` for one notice and reads the tags only from the part before `<result>`,
    as the old inline code did. An empty id or status comes back as None.
  - `ended_tasks(text)` and `ended_subagent(tool_response)`, new and public (exact text
    below).
  - `_claude_ends` now uses `_notice` and `ended_subagent`. Its docstring says so.
- `src/moxi_sessions/source.py`
  - `sidecar_labels` adds the label `plugin_steered`. It holds the sidecar's
    `pluginSteered` when that value is a JSON boolean, and None in every other case.
  - The docstring of `Header.labels` lists the new label.
- `src/moxi_sessions/find.py`
  - `Subagent` gains `plugin_steered: Any = None` as its last field, with a docstring
    paragraph.
  - `as_dict()` gives `plugin_steered` like the other labels.
  - Both Claude builders already pass `**labels`, so they carry it with no code change.
- `src/moxi_sessions/api.py`
  - Docstring: first line, the sentence on 18 and 19 after the sentence on 17, and two
    lines beside `subagents(source)`.
  - `_HOMES` has a new entry: `ended_tasks` and `ended_subagent` → `catalog`.
- `src/moxi_sessions/module.py`: the docstring, and `INTERFACES` gains 19.
- `README.md`
  - Two sentences on `plugin_steered` at the end of the paragraph on listing subagents.
  - "offers interfaces 2 to 17 and 19".
  - A new paragraph on 19 after the one on 17. It ends with "a module that calls them
    loads sessions with `interface=19`".
- `CHANGELOG.md`: one bullet, the first under `## Unreleased`.
- Tests: `test_catalog.py`, `test_source.py`, `test_find.py`, `test_api.py`,
  `test_session_facts.py`, `test_grok_api.py`, `test_page.py`.

## The two reads, for whoever builds on them

```python
def ended_tasks(text: Any) -> tuple[str, ...]:
    """The task ids whose end the Claude Code task notifications of a prompt tell, in
    the order of the notifications, each id once.

    `text` is a prompt as Claude Code's `UserPromptSubmit` hook gives it. It counts only
    when it opens with a notification (after its opening characters and white space);
    then each that follows the one before with only white space between is read too. A
    notification quoted in another's result is part of that one, and one after other
    text tells nothing. A notification tells an end when it has a task id and a status
    that is neither empty nor `INTERIM_STATUS`, and its note does not hold
    `INTERIM_NOTE`: any other status word is an end. Of two that name the same id the
    later decides, and the id stands at its place. The id is the `<task-id>`, never the
    `<tool-use-id>`, which can differ from the call a subagent's listing names.

    Whether an id is a subagent's (`subagents`) or a background shell's is not said
    here. Only Claude Code's notifications are read: text from another harness gives
    `()`, and so does anything that is not text. Never raises."""


def ended_subagent(tool_response: Any) -> str | None:
    """The agent id a Claude Code `Agent` tool call's result (older name `Task`) tells
    the end of, else None.

    `tool_response` is the object Claude Code's `PostToolUse` hook gives as
    `tool_response`, which a transcript line holds as `toolUseResult`. A finished
    subagent's result and a background start's both name it in `agentId`; a start's
    `status` is `LAUNCHED`, and that is no end. A result with no `status` is an end. A
    result of any other shape (no `agentId`, one that is not a non-empty string, not an
    object) gives None, and so does another harness's. Never raises."""
```

Both are importable as `moxi_sessions.api.ended_tasks` and `.ended_subagent`, which are
the same objects as `moxi_sessions.catalog`'s. Load sessions with `interface=19`.

## What changed in `_claude_ends`, line by line

1. The notice's tags were decoded in nine lines: a `tags` dict filled from `_TAG.findall`
   over the part before `<result>`, then `status = tags.get("status") or None`, then
   `interim = INTERIM_NOTE in note or status == INTERIM_STATUS`. Those lines are now
   `task_id, call, status, interim = _notice(notice)`. `_notice` holds the same
   expressions:
   - It splits at the first `<result>`.
   - It keeps the first tag of each name (`setdefault`) and strips it.
   - It turns an empty status into None.
   - It computes `interim` the same way.

   The tuple it gives `found` is the same `("note", at, status, interim, position)`. It
   is stored under the same keys in the same order (tool-use id, then task id), and
   `if key:` still skips an empty one. `_notice` gives None for an empty id, where the
   old code gave `""`, and `if key:` treats both the same way.
2. The result gate was
   `"agentId" not in result or result.get("status") == LAUNCHED or not isinstance(content, list)`.
   It is now `ended_subagent(result) is None or not isinstance(content, list)`.
   - Same: a non-dict result returns earlier, as before. A start (`async_launched`) is
     not an end. A result with no `status` is an end.
   - The one difference: a result whose `agentId` is there but is not a non-empty string
     (`""`, a number, null) is no longer taken as an end. Claude Code writes no such
     result: its `agentId` is always a hex id. No existing test holds one, and every
     existing test passes unchanged. I made the change because the brief asks for it
     ("let `_claude_ends` ask `ended_subagent`"), and without it the two readers would
     disagree on those shapes. It is the only place where an answer could differ, and
     only for a malformed line.
3. The docstring now names `ended_subagent` in place of `LAUNCHED` for the result's
   case. A new sentence says a notice is read by `_notice`, and that `_claude_ends`
   keeps interim and status-less notices, which `ended_tasks` leaves out.

Everything else in `_claude_ends` is unchanged:
- the queued/delivered digest logic;
- the readings of `queue-operation`, `attachment` and `isMeta` (with `anywhere=True`);
- resume and stop;
- `status` taken from `toolUseResult.status`;
- a result never replacing a notification.

## Readings a to f

- **a (minor)**: the later notice about an id decides, as reading a says.
  - Each notice that names an id first removes the id from the ordered result, then puts
    it back only if that notice is an end. So an id stands at the place of the notice
    that decides it: `a1 end, a2 end, a1 end` gives `("a2", "a1")`.
  - The brief does not say where a repeated id stands, so this is my choice. It
    forecloses nothing.
- **b (minor)**: kept as the brief says. `_notice` gives the facts. `_claude_ends` still
  takes a notice with no status as an end with status None. `ended_tasks` leaves it out.
  - Found in the code: an empty `<status></status>` (or blank) is the same case.
    `_claude_ends` turns it into None today, so the transcript reads it as an end with
    status None while `ended_tasks` gives none.
  - The agreement table shows both cases as the only differences
    (`test_a_notice_with_no_status_ends_a_subagent_in_the_transcript_alone`, two cases).
- **c (minor)**: an `agentId` with no `status` is an end in both readers. Tested in both.
- **d (minor)**:
  - `Subagent.as_dict()` gives `plugin_steered`, null where it isn't said.
  - `SHAPE` is not touched.
  - `Header.labels` of a subagent has the key, because it comes from `sidecar_labels`.
    The test that compares the labels whole now has it.
  - `Header.as_dict()` gives `labels` as it did, with one more key.
- **e (minor)**: page.py, pagehandlers.py and web/ are not touched. `/api/subagents`
  builds its rows in `pagehandlers._entry` from a fixed list of names, so its answer has
  no new key.
- **f (minor)**: neither read takes a harness, and both docstrings say they read Claude
  Code's forms alone. Another harness's text, for example a Codex prompt, doesn't open
  with `<task-notification>` and gives `()`. Another harness's tool result has no
  `agentId` and gives None.

## Other findings and decisions

- **`<task-id>` against `<tool-use-id>` (minor, noted, no change).** `_claude_ends`
  matches a notice on its tool-use id too, and `ended_tasks` never gives it, as the
  design says. So a notice with no `<task-id>` whose `<tool-use-id>` is the call a
  subagent's sidecar names:
  - is an end in the transcript;
  - gives `()` from `ended_tasks`.

  In the agreement table, the notices carry a tool-use id that differs from the
  listing's, as Claude Code 2.1.355 wrote it for a plugin's fork. That way, "a notice
  with no task id" agrees: neither reader ends it. A caller that has only the tool-use
  id can still match it against `Subagent.tool_use_id` itself.
- **Narrowing for a malformed `agentId` (minor).** See "What changed in `_claude_ends`",
  item 2.
- **Docstrings (minor).** Two paragraphs were reflowed:
  - the label paragraph in `Subagent`'s docstring in find.py;
  - one line of `Header`'s docstring in source.py.

  This keeps lines short. The other open build does not touch those lines.
- **module.py (minor).** The line "entries check out now), the verb `moxi sessions`, ..."
  was split so that the text on 18 and 19 sits on lines of its own. It now reads
  "...entries check out now; this version doesn't offer interface 18; interface 19 is 17
  plus ...subagent)," followed by "the verb `moxi sessions`, whose `upload` reads export
  files into". A merge with the other build places both at that point.
- **No new restriction ships.** No version number or requirement floor changed.

## Every line that pins or names the interface number (at the build commit)

- `src/moxi_sessions/api.py:1`: "interfaces 2 to 17 and 19".
- `src/moxi_sessions/api.py:48-50`: "This version doesn't offer interface 18. Interface
  19 is interface 17 plus ...".
- `src/moxi_sessions/api.py:81`, `:83`: "(interface 19)" on the two lines beside
  `subagents(source)`.
- `src/moxi_sessions/api.py:296`: the `_HOMES` entry. It names no number, but it is the
  line a merge places.
- `src/moxi_sessions/module.py:3`: "It offers interfaces 2 to 17 and 19".
- `src/moxi_sessions/module.py:23-25`: "this version doesn't offer interface 18;
  interface 19 is 17 plus ...".
- `src/moxi_sessions/module.py:39`: `INTERFACES = frozenset({2, ..., 17, 19})`.
- `README.md:1711`: "offers interfaces 2 to 17 and 19".
- `README.md:1781-1791`: the paragraph on 18 and 19, ending with `interface=19`.
- `CHANGELOG.md:5`: "Interface 19 is interface 17 plus ... Interface 18 is not offered."
- `tests/test_api.py:25`: `test_the_announcement_offers_interfaces_2_to_17_and_19`.
- `tests/test_api.py:26`: the set.
- `tests/test_api.py:79-81`: 18 doesn't load, 19 loads, 20 doesn't.
- `tests/test_api.py:149`: `test_interface_19_adds_the_reads_of_a_subagents_end_and_its_plugin_mark`.
- `tests/test_grok_api.py:7`: the set.
- `tests/test_page.py:258`: the set.
- `tests/test_session_facts.py:363`: the set.
- `tests/test_session_facts.py:367-369`: 18 doesn't load, 19 loads, 20 doesn't.

The old pin `assert modules.load("sessions", interface=17).ok` (test_api.py:78,
test_session_facts.py:366) is unchanged. The memory package's README names "moxi-sessions
with interface 17" as its own requirement, and is not touched.

## Tests added and what each proves

All tests were written before the code. A first run against the unchanged code gave 73
failed and 13 passed: every new test failed on the missing names, the missing key or the
missing set member. The 13 that passed were existing tests selected by the same `-k`.

**tests/test_catalog.py**: these tests use `catalog_module.ended_tasks` and
`.ended_subagent`, so the import line is unchanged.

- `test_ended_tasks_takes_any_status_but_running_as_an_end`: completed, failed, killed
  and an unknown word each give the id.
- `test_ended_tasks_takes_no_end_from_a_notice_that_tells_none`: no end from an interim
  note, `running`, no status, an empty status, a blank status, no task id, or an empty
  task id.
- `test_ended_tasks_reads_each_notice_that_follows_with_only_white_space_between`:
  - two ends give both ids in order;
  - with one interim, or one `running`, only the other;
  - a notice after "then" text is not read.
- `test_ended_tasks_does_not_read_a_notice_quoted_in_anothers_result`: an outer end with
  a quoted end of another id gives only the outer. An interim outer notice with a quoted
  end gives `()`.
- `test_ended_tasks_reads_no_notice_after_other_text`: other text, a preamble, or one
  character before the notice: nothing is read.
- `test_ended_tasks_skips_the_opening_characters_and_white_space_before_the_first`: a
  BOM, a zero-width space, spaces and a tab come before the notice.
- `test_ended_tasks_takes_the_later_of_two_notices_about_one_id` (reading a):
  - end then interim gives `()`;
  - interim then end gives the id;
  - end then end gives the id once;
  - order is by the notice that decides.
- `test_ended_tasks_raises_nothing_on_any_input` (11 cases): an unclosed notice, a bare
  opening tag, empty text, blanks, None, an int, a float, bytes, a list, a dict, and a
  lone surrogate.
- `test_ended_tasks_reads_an_unclosed_notice_to_the_texts_end`: the unclosed notice
  gives its id, as `_notices` reads to the text's end. Also `None`, `""` and `5` give
  `()`.
- `test_ended_tasks_gives_the_task_id_of_a_whole_notice_never_its_tool_use_id`: the
  2.1.355 notice whole, and twice.
- `test_ended_subagent_gives_the_agent_id_of_a_finished_call`:
  - the 2.1.355 key set of a finished result;
  - `failed`;
  - no status (reading c).
- `test_ended_subagent_gives_none_for_a_start_or_another_shape` (11 cases): a background
  start with the 2.1.355 keys, a fork's start, no `agentId`, empty, a number, null, a
  list, text, None, an int, `{}`.
- `test_the_hooks_reads_and_the_transcripts_say_the_same_end` (14 cases). For each
  notice or result, what the read says matches what `Catalog.subagent_times` says.
  - For notices, the transcript is a background `Agent` call plus a `task-notification`
    user line.
  - For results, it is the call's tool result.
- `test_a_notice_with_no_status_ends_a_subagent_in_the_transcript_alone` (2 cases,
  reading b): with no status or an empty status, the transcript gives an end with status
  None and `ended_tasks` gives `()`.

**tests/test_source.py**

- `test_a_subagents_header_carries_its_parent_and_sidecar_labels`: the whole-labels
  comparison gains `"plugin_steered": None`.
- `test_a_sidecars_plugin_mark_is_read_as_a_boolean_alone` (6 cases): `true` → True,
  `false` → False; `"true"`, `1`, `null` and `{}` → None. Checked both through
  `sidecar_labels` and through the header.
- `test_a_sidecar_that_does_not_say_leaves_the_plugin_mark_unknown`: a sidecar without
  the key, no sidecar, a broken sidecar, a sidecar that is a JSON list, and a path that
  does not exist all give None.

**tests/test_find.py**

- `test_a_subagent_entry_says_whether_a_plugin_steers_it`: entries with `true`, with
  `false`, without the key, with no sidecar, and a workflow agent with `true`. Checked on
  the entries and in `as_dict()`.
- `test_a_subagent_entry_through_a_cut_list_says_whether_a_plugin_steers_it`: the same
  through a cut list (`_cut_subagents`). It uses `test_cut_read`'s `own_roots` and `cut`,
  as test_catalog does.
- `test_another_harnesss_subagent_entry_leaves_the_plugin_mark_unsaid`: a Codex child
  has None, on the entry and in `as_dict()`.

**tests/test_api.py**

- The renamed set test.
- The load pins: 18 and 20 refused, 19 loaded.
- `test_interface_19_adds_the_reads_of_a_subagents_end_and_its_plugin_mark`:
  - both names in `__all__`;
  - `api.X is catalog.X`;
  - parameter names `["text"]` and `["tool_response"]`;
  - `api.Subagent is find.Subagent`;
  - `plugin_steered` defaults to None.

**tests/test_session_facts.py, test_grok_api.py, test_page.py**: the set, and in
session_facts the loads of 19 and 20.

The existing tests of a subagent's end ran with no change to them and pass: test_page.py
from about 676 to 1060, and test_catalog.py's cut-list one. 89 tests were selected by
`-k "subagent or notification or interim or ended"` over test_page.py and
test_catalog.py. No added test waits on time, a process or a socket, so no five-times
run was needed.

## Suites run

Every run used umask 022, `UV_PYTHON=3.12` and an ordinary user, in place, in
packages/sessions.

- New and touched files, before the code: 73 failed, 13 passed (the expected red).
- Touched files, after the code: test_catalog, test_source, test_find, test_api,
  test_session_facts, test_grok_api, test_page. 368 passed, 1 skipped, 2.8 s.
- Existing subagent-end tests: 89 passed.
- Whole sessions suite without the browser tests (`--ignore-glob='tests/test_browser_*'`,
  plus the package's default `-m 'not browser and not slow and not build and not live'`),
  `-n 4`. It ran twice, the second time on the final tree: 2515 passed, 10 skipped,
  0 failed, 27 s wall. The 10 skips are all Windows-only tests: 8 in
  test_archives_windows.py, 1 in test_muse_read.py and 1 in test_opencode.py (long
  paths). No browser test was run: no page source changed.
- `uv run --locked moxi-dev check --static` from the repo root: exit 0. Every step
  passed: tags, refs, names, ruff, renames, release, pronouns, machine, times, reads. No
  `renames.tsv` row was needed.
- `uv run --locked moxi-dev check --only lint`: exit 1. The only failure is the known
  deptry `DEP001 '_wmi'` in packages/moxi-dev/tests/test_kit.py:868, which belongs to
  this sandbox and not to this change. sessions' lint and the import contracts passed.

## Owed by the lead on Windows and macOS

Run these test files there; each was added to or changed:
- packages/sessions/tests/test_catalog.py
- packages/sessions/tests/test_source.py
- packages/sessions/tests/test_find.py
- packages/sessions/tests/test_api.py
- packages/sessions/tests/test_session_facts.py
- packages/sessions/tests/test_grok_api.py
- packages/sessions/tests/test_page.py

Nothing in the new tests depends on Linux: paths come from `tmp_path` and the kit, and
there are no permissions or processes. The notice's `/tmp/session/...` path is text
inside a notice, never opened.

## Deploy steps

None: no config, no setting, no store migration.

## What the lead should know before the local checks

- The other open build (interface 18) edits the same lines in api.py, module.py,
  README.md, CHANGELOG.md and the four set pins. Mine sit as their own sentences and set
  members.
- In module.py the line after "entries check out now" was split (see above).
- In test_api.py the set test is renamed `..._2_to_17_and_19`. With both builds merged,
  it becomes `..._2_to_19` and the set becomes {2..19}.
- The sentences "This version doesn't offer interface 18" in api.py, module.py,
  README.md and CHANGELOG.md, and the `assert not ... interface=18` pins in test_api.py
  and test_session_facts.py, go away when 18 lands.

## The scan

Command: `timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD
--from 1277d0a4f7de802afa78225ad91c4b5a82478cde .`, run after both commits. Its exit code
and output are given in the session's final message, because this file is part of the
commit it scans. My own read of the diff found no home path, machine name, user name,
token or key. The only path in it is the made-up `/tmp/session/tasks/...` that the brief
gives inside a test notice.

## Things in the brief that didn't fit the code

- `_claude_ends` "keeps all it does today" against asking `ended_subagent`. These
  conflict only for a result with a malformed `agentId`. I took the brief's explicit
  instruction; see "What changed in `_claude_ends`", item 2.
- Reading b also covers an empty status. The brief named only "no status", but the code
  treats both the same.
- The agreement test holds only when the notice's tool-use id is not the listing's call.
  See "`<task-id>` against `<tool-use-id>`" above.

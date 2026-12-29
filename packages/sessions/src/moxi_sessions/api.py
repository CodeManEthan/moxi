"""sessions' interfaces 2 to 23, the module other Moxi modules import
(`moxi_sessions.api`).

Interface 3 is interface 2 plus `retention()` and `Retention`; interface 4 is interface 3
plus the list's reads (`sessions_list`, `sessions_more`, `sessions_newest`,
`session_dirs`, `session_opened`); interface 5 is interface 4 plus `session_facts`;
interface 6 is interface 5 plus the archive folders: `corpus`, `find`'s
`include_archives`, `Found.unknown`, a listing's `is_archive`, `absent`, `empty` and
`shadowed`, `archive_dirs`, `archive_answers` and `ArchiveAnswer`, and `Retention`'s
`archive_dirs`; interface 7 is interface 6 plus who wrote a message and what it opens
with (`writer`, `WRITERS`, `OPENING`, `opening`, `OUTPUT_WRAPPERS`, `opens_with_output`,
`opens_with_tag`) and the local-path cut (`cut_local`); interface 8 is interface 7 plus
the ordered harness roots (`roots`, `HarnessRoot`, `LIVE`, `COWORK`, `CLOUD`, `UPLOADED`,
`ARCHIVE`, `HELD_IN`), `cowork_dirs()`, `session_of(harness, root, path)`, `Listing.held_in`,
a row's `held_in`, `find` and `sources` reading a root handed in by its kind, Grok
Build's reader (`grok`) and `testing.GrokSession`, Pi's session-file reader (`pi`), and
the `SkillLoad` record and
`SKILL_LOAD_VERSION`, which a caller that keeps loads uses to decide when to read every
source again. Interface 9 is interface 8 plus `turn_end` and `TurnEnd`
(`moxi_sessions.turnend`), whether an Antigravity session's last turn has ended.
Interface 10 is interface 9 plus the `unmapped` kind (`Unmapped`), which an Antigravity
read gives for every record it doesn't map, where interface 9 gave `other`: a caller
whose `kinds` names `other` gets none of them, and one that names `unmapped` gets them.
Interface 11 is interface 10 plus Muse Code's full record mapping (interface 10's
`muse` mapper mapped only a model completion), `muse.CHECKED_VERSIONS`, and
`testing.MuseSession`.
Interface 12 is interface 11 plus the cut list (`make_cut_list`, `CutListMade`,
`find_markers`, `MarkerHits`, `MarkerHit`) and the roots a tool call reaches
(`named_under`).
Interface 13 is interface 12 with no new name: the number says Grok's and Muse's readers
are right. A `records_since` on a file that ends on a held prompt is `complete`, an
assistant message's writer is `model`, `session_of` names a Muse session, and a Muse
header with no recorded `cwd` gives its workspace root.
Interface 14 is interface 13 plus `named_under`'s `exceptions` and `strict`, the
variables a tool call changes (`changed_env`) and the loopback origin a text names
(`find_loopback`).

Interface 15 is interface 14 with no new name: an Antigravity prompt, answer, thought,
tool call and tool output, which interface 13 gave as `unmapped` or not at all, come as
`message`, `tool_call` and `tool_result` records, and a caller whose `kinds` names
`unmapped` no longer gets them. Its requests are what they were.
Every call of interface 7 behaves as it did for the other harnesses.
Interface 16 is interface 15 plus uploads (`upload_files`, `uploads`, `remove_upload`,
`formats`, the format contract and the groups `moxi.sessions.formats` and
`moxi.sessions.stored`), and the upload store as a root of `held_in` `UPLOADED`.
Interface 17 is interface 16 plus how a cut list's entries check out now
(`check_cut_list`, `CutListCheck`).
Interface 18 is interface 17 plus the cloud sessions' list: `cloud_add(session, *, source)`
records a cloud Claude Code session (raising `CloudRefused` for a form Moxi can't pull;
for a source no person types, `startup` or `cloud-cli`, it records nothing and returns
None while `cloud.enabled` is off), `cloud_sessions()` gives every entry of the list, `cloud_pull(session=None)` pulls one
session, or every due one, now (raising `moxi_sessions.cloudstop.Stopped` while pulls are
stopped because one couldn't be shown to have used no model), and `cloud` is the module that places the store
(`cloud.store_root()`, `cloud.store_path(sid)`) and makes a session's store id
(`cloud.store_id(key)`).

Interface 19 is interface 18 plus the end of a
Claude Code subagent as a hook reads it (`ended_tasks`, `ended_subagent`), whether a
plugin started a subagent (`Subagent.plugin_steered`), whether a cut list holds a session
(`cut_list_holds`), and a copy of a cut session the harness can resume
(`copy_cut_session`).
Interface 20 is interface 19 plus a prompt typed while the agent worked, read as the
person's message, and `Message.sent`. Interface 21 is interface 20 plus Grok Build's and
Muse Code's helpers in `subagents()` and in `sources()` (a Grok helper, once listed as a
main session, is a `subagent` with its parent), `ToolCall.context_tokens`, a size
read (`last_context`, `first_context` and `ContextSize`), and GitHub Copilot CLI as a
harness (`copilot`): its sessions found, listed and read, a helper's lines read as the
helper's source (the session's file and its `agent_id`), its helpers in `subagents()`,
and `helpers=True` on `records` and `records_since`, which reads every agent's lines of
a Copilot file, each record naming its agent. Interface 22 is interface 21 plus one kept
line for a session, `save_description` and `descriptions`. Interface 23 is interface
22 plus the `chat` harness in `HARNESSES`, the `chat` line format and id validator,
`ChatSession` in the format contract, and `remove_upload`'s `app` argument.
A caller loads sessions with the newest interface whose names it uses, or whose readers
it relies on.

The one shape (`moxi_sessions.shape`):

* `SHAPE`, the shape version written at the top of every JSON document sessions writes.
* `HARNESSES`, the harness names sessions reads, including `chat` (interface 23).
* The record kinds: `Record`, `Request`, `Message`, `ToolCall`, `ToolResult`, `Marker`
  (with `MARKERS`), `Limits` (with `LimitWindow`), `Malformed` and `Other`, by name in
  `KINDS`, which also holds `hook` (`shape.Hook`: what a hook added or refused, read
  from Claude Code's transcript only), `skill_load` (`SkillLoad`, interface 8) and
  `unmapped` (`Unmapped`, interface 10: a record kept with its type, key names
  (nested keys as names only) and top-level metadata values only, never its
  content);
  `SKILL_LOAD_VERSION` (interface 8); `UNKNOWN` and `known`; `to_json`, `from_json` and
  `document`.

Finding sessions:

* `find(harness, session_id, *, root=None, include_archives=False)`: where a harness keeps
  a session's records, with every root asked and its outcome (`Found`, `Probe`, `Hit`).
  With no root it asks every non-archive root: the reading process's root, then every
  configured account in the core `accounts` list, then for Claude each Cowork root and the
  store of pulled cloud sessions, then the upload store. `include_archives=True` asks the
  archive folders
  afterwards (interface 6), and `Found.unknown` says a folder didn't answer.
* `sources(harness, *, root=None, modified_since=None, heads=True)`: every source under a
  root, with its reuse keys (`Listing`, `Listed`).
* `corpus(harness, *, since=None, heads=True)` (interface 6): every folder of a harness,
  its live roots, for Claude its Cowork roots and the cloud store, and then its archive
  folders, one `Listing` each, a later folder leaving out the sessions an earlier one
  holds.
* `subagents(source)`: a session's subagents, `listed`, `none`, `unreadable` or
  `unsupported` (`SubagentListing`, `Subagent`).
* `ended_tasks(text)` (interface 19): the task ids whose end the Claude Code task
  notifications a prompt opens with tell, as the prompt hook gets the prompt.
* `ended_subagent(tool_response)` (interface 19): the agent id a Claude Code `Agent`
  call's result tells the end of, as the `PostToolUse` hook gets the result; None for a
  background start.
* `Source`, `Header`, `Unreadable`; `root(harness, environ)` and `root_origin(harness)`,
  each harness's first live root and where it came from; `roots(harness, env)` and `HarnessRoot`
  (`path`, `held_in`), every root in shadowing order (`LIVE`, `COWORK`, `CLOUD`, `UPLOADED`,
  `ARCHIVE`, `HELD_IN`); `cowork_dirs(env)`, each existing Cowork root when
  `cowork.enabled` is true; `session_of(harness, root, path)`, the session a path under a
  root belongs to (interface 8).

Reading one source (`Read`, `Back`, `LastRequest`, `Batch`, `Window`):

* `records(source, *, kinds=None, keep_raw=False, helpers=False)`: every record,
  forward; `helpers` (interface 21) reads a Copilot file's every agent, and changes
  nothing for another harness.
* `records_back(source, *, kinds=None, block=BLOCK, limit=BACK_LIMIT, read_head=False)`: the
  records newest first.
* `last_request(source, *, synthetic=False, limit=BACK_LIMIT)`: the newest request on the
  source's own chain.
* `last_context(source, *, limit=BACK_LIMIT)` and `first_context(source)` (interface 21):
  the newest and the first size the source's own chain gives, a `ContextSize(tokens,
  time, holds_output, ended)`: on Grok Build a tool call's `context_tokens`, elsewhere a
  request's input count.
* `records_since(source, cursor=None, *, kinds=None, max_bytes=None, helpers=False)`: the
  records written since a cursor (`CURSOR_VERSION`), and the cursor to hand back;
  `helpers` as `records` takes it.
* `window(source, *, turns=5, before=None, limit=WINDOW_LIMIT)`: the last turns, with a
  position to page back.

A session's description (interface 22; `moxi_sessions.descriptions` says how a line is
made and kept):

* `save_description(harness, session_id, text)`: keep one short line for a session, made
  from `text`: one line, redacted when secrets is installed, at most 120 characters. True
  when the store holds it, False when there is no line or it can't be kept. The wait for
  another process that holds the store ends after about a second; the redaction before it
  has no limit, and can take some seconds on secrets' fallback engine.
* `descriptions(keys, *, timeout_s)`: the kept lines of the sessions `keys` names as
  `(harness, session_id)` pairs, by pair, redacted again; `{}` when the store is missing
  or can't be read, and while a cut list is configured. The call ends at `timeout_s`,
  with `{}` when the answer isn't there, loading secrets and the redaction included.

Archive folders (interface 6; `moxi_sessions.archives` says how a folder answers):

* `archive_dirs(harness)`: the archive folders sessions' config names for a harness, in
  order (`claude.archives`, `codex.archives`; none for OpenCode).
* `archive_answers(paths, *, fresh=False, wait_s=None)`: whether each folder answers
  now (`ArchiveAnswer`: `ok`, `reason`, `empty`), all tested together within one
  `archives.answer_wait_s`; `fresh` takes no answer this process kept.

sessions never writes, moves, deletes or locks anything in an archive folder.

The cut list (interface 12; `moxi_sessions.cutlist` says what it holds):

* `make_cut_list(at, dest, *, exclude_sessions=(), session_cuts=None, harnesses=None)`:
  write the list of the Claude Code, Codex and Pi transcript files as they stood at the
  moment `at`, each with the byte it is read to and the hash of the bytes before it, to
  `dest` (`CutListMade`: the counts, the harnesses left out and what could not be read).
  `session_cuts` maps a session to an earlier moment it is cut at instead.
* `find_markers(at, markers, *, harnesses=None)`: for each session, its earliest record
  before `at` whose text holds one of the `markers` lines, read from every file such a
  list would hold (`MarkerHits`, `MarkerHit`: the time, the marker, the file, and the
  record's kind and writer).
* `check_cut_list(path)` (interface 17): how the entries of the cut list at `path`
  check out now, as a read through it checks them (`CutListCheck`: the entries, those
  changed, gone or in an archive folder that doesn't answer, and the sessions with an
  entry changed or gone).
* `cut_list_holds(cut_list, session, *, harness)` (interface 19): whether the cut list at
  `cut_list` holds an entry for a session of `harness`.
* `copy_cut_session(cut_list, session, *, work_dir, env=None)` (interface 19): copy a
  session's entries of the cut list at `cut_list`, each up to its byte, under a new id into
  the live home the harness has in `env` (this process's environment with None), where it
  looks for the sessions of `work_dir`, and return the new id. Refused (ValueError) for a session the list holds no entry for or an entry
  changed or gone since the cut, with nothing written.

The roots a tool call reaches (interface 12; `moxi_sessions.readguard` says how a call
is read), with `exceptions`, `strict` and the two other calls in interface 14:

* `named_under(call, roots, *, reach=False, escapes=(), exceptions=None, strict=False)`:
  the roots of `roots` that turns' tool call `call` reaches, read as the transcript-read
  guard reads a call's paths as written (no glob, variable or `cd` of a shell command is
  followed), with every file a write call touches as turns' `touched_files` reads them:
  each root a path it names is at or under, through a form, as written or real, under
  none of the folders `exceptions` maps that root to; with `reach`, also each root at or
  under a path it searches below or a shell command's working folder, whatever its
  exceptions. A shell command running a `moxi` verb named in `escapes` passes. `strict`
  reads the call for a guard that fails closed: every tool by its input, every spelling
  of a path, and an escaped command's assignments and redirects. Raises ValueError for a
  Pi path Pi's reader can't place and, with `strict`, for any call it can't read or that
  is past its bounds (`moxi_sessions.strictread`), and LookupError when a call needs
  turns' reader and turns can't be loaded.
* `changed_env(call, names)`: the first variable of `names` a command in `call` may set or
  unset, or None: one whose whole name a word holds other than to read it (`$NAME`).
  Raises ValueError when the command can't be read.
* `find_loopback(text)`: the first loopback origin in `text`, read as `cut_local` reads
  one, or None.

Each harness's transcript retention (interface 3):

* `retention(env=None)`: how long each harness keeps its transcripts, as set: Claude
  Code's `cleanupPeriodDays` and Codex's compression switch and its archive folder, for
  each config folder sessions reads (the environment's, then each configured account's),
  Muse Code's and Grok Build's settings, that Pi deletes no session by age, and that
  sessions reads no setting for OpenCode and Antigravity (`Retention`, with the lines a
  setup prints). It reads and changes nothing else.

Uploads (interface 16; `moxi_sessions.uploads` and `moxi_sessions.formats` say how):

* `upload_files(paths, *, names=None, format=None)`: read one set of export files into
  the upload store (`UploadResult`, each session `added`, `updated`, `unchanged`, `kept`,
  `here` or `refused`), then call each `moxi.sessions.stored` entry point with each
  harness and the ids it added or updated.
* `uploads(harness=None)`: what the store holds, as the record says (`StoredSession`).
* `remove_upload(harness, session, *, app=None)`: remove one stored session.
* `formats()`: every format an upload asks, in order. A format (`FORMATS_GROUP`, the
  entry-point group `moxi.sessions.formats`) has `name`, `doc`, `claims(member)`,
  `read(member)` and optionally `pick(members)`; it reads a `Member` and yields a
  `ChatSession`, `FileSession` or `OpenCodeSession` (`MemberSession`), and `pick` answers a `Pick`.
  `STORED_GROUP` names `moxi.sessions.stored`.

The list of sessions (interface 4; `moxi_sessions.lists` says what each answers):

* `sessions_list(*, recent_s=None, now=None, harness=None, since=None, until=None,
  work_dir=None, find=None)`: the main sessions of the harnesses on the machine as plain
  data: the counts, and the groups a list is cut into (the sessions active recently, one
  group per day for seven days, the rest as a count) with the first rows of each.
* `sessions_more(*, group, recent_s=None, kind=None, before=None, now=None, ...)`: the
  next rows of one group, from the place an answer gave.
* `sessions_newest(*, recent_s=None, now=None, limit=30, ...)`: the same sessions as one
  run, newest change first, with no groups.
* `session_dirs(*, harness=None, since=None, until=None, find=None, limit=200)`: the
  folders those sessions ran in, with how many each holds.
* `session_opened(*, harness, session, recent_s=None, now=None)`: one session's row
  with its last reply, its newest subagents and the command that picks it up again.

Sessions named by key (interface 5):

* `session_facts(keys)`: for up to 200 `(harness, session)` pairs, each session's name,
  folder and start, `{sessions: [{harness, session, name, folder, started}], roots:
  [{harness, root, reason}]}`: one item per pair that is a main session, in the order
  asked, none for a pair no root holds; `roots` names the roots that were not listed
  whole. The name is the one a list's row carries. It reads the head of each session
  it answers, and the last turn of a Claude Code session; no turn of a Codex or an
  OpenCode session.

`recent_s` left out is the setting `list.recent_s`. These reads take no cache from the
caller: each reads the roots the calling process's environment and sessions' config name,
and keeps what it read in that process's memory. A page server answers from what its own
process has read; a caller in another process pays its own cold reads on its first call.

Writing records for tests:

* `testing`: the builders other modules' tests write harness records with
  (`ClaudeTranscript`, `CodexRollout`, `OpenCodeDb`, `CoworkAudit`, and, in interface 8,
  `GrokSession`, and, in interface 11, `MuseSession`), and `archive_tests` and
  `forget_archive_answers`, which hold how sessions tests archive folders for a test's
  block (see `moxi_sessions.testing`). A test reaches them through this module, as it
  reaches every other name sessions offers.

Who wrote a message (interface 7; `moxi_sessions.writer` says each value):

* `writer(record)`: who a message or tool call's harness says wrote it, from its role,
  `injected`, `origin_kind` and flags, never its text: `person`, `model`, `peer`,
  `coordinator`, `unknown`, `channel`, `hook`, `task`, `harness` or `summary` (`WRITERS`);
  None for any other record.
* `OPENING`: the characters every test of what a message opens with skips first, as one
  string (U+0000 to U+0020, U+007F to U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029,
  U+202F, U+205F, U+3000 and every Cf character), and `opening(text)`, the text without
  them at its front. Claude Code's and Codex's wrapper tests skip exactly these.
* `OUTPUT_WRAPPERS`: the tags a harness or a fleet tool puts around output in a user
  message; `opens_with_output(text)` and `opens_with_tag(text)` (`<` and a letter of
  any script), each after the opening characters.
* `cut_local(text, env=None)`: the text with each loopback origin made `local` and each
  local path (under the home folder `env` names, `~/`, `$HOME/`, `/home/`, `/tmp/`,
  `/root/`, `/etc/`, `/var/`, `/usr/`, `/opt/`, `/mnt/`, `/media/`, `/run/` or `/srv/`)
  cut to its last segment, a redaction placeholder in it taken whole, as text leaving
  the machine needs (`moxi_sessions.pathcut`).

Each harness's mapping, and the line reads under the records:

* `chat` (interface 23): the line format and `valid_key`, which accepts bare and
  app-qualified chat ids.
* `claude`: `parse_line`, `iter_entries`, `stream_entries`, `parse_timestamp` and
  `MALFORMED` (the one decoder); `SAFE_ID_RE`, the session ids a search accepts, and
  `MISS`, a probe's outcome when a root holds no such session.
* `codex`: the lists a rollout is recognised by (`TOP_KINDS`, `EVENT_KINDS`,
  `RESPONSE_KINDS`, `META_KEYS`, `HISTORY_MODES`) and the versions the mapping was checked
  against (`CHECKED_VERSIONS`).
* `opencode`: OpenCode's database reader, with the errors a failed read raises
  (`MissingSession`, `UnknownSchema`, `QueryFailed`, each an `Unreadable`), the versions
  the mapping was checked against (`CHECKED_VERSIONS`) and the session row's totals
  (`TOTALS`).
* `grok` (interface 8): Grok Build's JSONL mapper.
* `muse` (interface 11): Muse Code's session-file mapper, with the versions the
  mapping was checked against (`CHECKED_VERSIONS`).
* `pi` (interface 8): Pi's session-file reader, which reads a file it is handed
  (`conversation`, `head`, `Mapper`, `request_api`, `is_carried`) and lists nothing.
* `read_back(path, *, block, limit, read_head=False)`: a record read backwards, its lines
  newest first with the unterminated flag, line 1 when asked, and how the read ended.
* `projects_root(environ)`: Claude Code's projects root in an environment; with None, the
  root for a session that stated none (config `claude.projects`).

Every name is imported on first use, so importing this module costs next to nothing, and a
caller that never reads OpenCode never imports `sqlite3`.

sessions decides nothing about a session: which lines count and what a miss or an ending
means are the caller's.
"""

from __future__ import annotations

import importlib
from typing import Any

#: Each name's home module, under this package. A name whose home is itself a module
#: (`claude`, `codex`, `opencode`, `testing`, `cloud`) is that module.
_HOMES: dict[str, str] = {
    **dict.fromkeys(("cloud",), ""),
    **dict.fromkeys(("chat", "claude", "codex", "opencode", "muse", "grok", "antigravity",
                    "pi", "testing"), ""),
    **dict.fromkeys(("projects_root",), "claude"),
    **dict.fromkeys(("save_description", "descriptions"), "descriptions"),
    **dict.fromkeys(("turn_end", "TurnEnd"), "turnend"),
    **dict.fromkeys(("retention", "Retention"), "retention"),
    **dict.fromkeys(("sessions_list", "sessions_more", "sessions_newest",
                     "session_dirs", "session_opened", "session_facts"), "lists"),
    **dict.fromkeys(("read_back",), "reader"),
    **dict.fromkeys(("writer", "WRITERS", "OPENING", "opening", "OUTPUT_WRAPPERS",
                     "opens_with_output", "opens_with_tag"), "writer"),
    **dict.fromkeys(("CloudRefused", "cloud_add", "cloud_sessions"), "cloud"),
    **dict.fromkeys(("cloud_pull",), "cloudpull"),
    **dict.fromkeys(("cut_local", "find_loopback"), "pathcut"),
    **dict.fromkeys(("named_under",), "readguard"),
    **dict.fromkeys(("changed_env",), "strictread"),
    **dict.fromkeys(("make_cut_list", "CutListMade", "find_markers", "MarkerHits",
                     "MarkerHit", "check_cut_list", "CutListCheck", "copy_cut_session",
                     "cut_list_holds"),
                    "cutlist"),
    **dict.fromkeys(("Unreadable",), "errors"),
    **dict.fromkeys(("Source", "Header", "root", "root_origin", "roots", "HarnessRoot",
                     "LIVE", "COWORK", "CLOUD", "UPLOADED", "ARCHIVE", "HELD_IN"),
                    "source"),
    **dict.fromkeys(("cowork_dirs",), "cowork"),
    **dict.fromkeys(("upload_files", "uploads", "remove_upload", "UploadResult",
                     "MemberResult", "SessionResult", "StoredSession"), "uploads"),
    **dict.fromkeys(("formats", "ChatSession", "Member", "Pick", "FileSession", "OpenCodeSession",
                     "MemberSession"), "formats"),
    **dict.fromkeys(("archive_dirs", "archive_answers", "ArchiveAnswer"), "archives"),
    **dict.fromkeys(("find", "sources", "corpus", "subagents", "session_of", "Found", "Probe",
                     "Hit", "Listing", "Listed", "SubagentListing", "Subagent"), "find"),
    **dict.fromkeys(("ended_tasks", "ended_subagent"), "catalog"),
    **dict.fromkeys(("records", "records_back", "last_request", "records_since",
                     "window", "Read", "Back", "LastRequest", "Batch", "Window",
                     "ContextSize", "first_context", "last_context",
                     "CURSOR_VERSION", "BLOCK", "BACK_LIMIT", "WINDOW_LIMIT"), "read"),
    **dict.fromkeys(("SHAPE", "UNKNOWN", "known", "Record", "Request", "Message",
                     "ToolCall", "ToolResult", "Marker", "MARKERS", "LimitWindow",
                     "Limits", "Malformed", "Other", "SkillLoad", "SKILL_LOAD_VERSION", "Unmapped",
                     "KINDS", "HARNESSES", "to_json", "from_json", "document"), "shape"),
}

__all__ = [*_HOMES]


#: Names that are another module's under a name of their own here.
_ALIASES = {"FORMATS_GROUP": ("formats", "GROUP"), "STORED_GROUP": ("formats", "STORED_GROUP")}

__all__ += [*_ALIASES]


def __getattr__(name: str) -> Any:
    if name in _ALIASES:
        home_module, own = _ALIASES[name]
        value = getattr(importlib.import_module(f"{__package__}.{home_module}"), own)
        globals()[name] = value
        return value
    home = _HOMES.get(name)
    if home is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if home == "":
        value = importlib.import_module(f"{__package__}.{name}")
    else:
        value = getattr(importlib.import_module(f"{__package__}.{home}"), name)
    globals()[name] = value              # later lookups find it without coming here
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

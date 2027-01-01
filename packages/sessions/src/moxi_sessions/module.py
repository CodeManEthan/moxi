"""The announcement of Moxi's sessions module, which moxi.modules reads.

It offers interfaces 2 to 23, the read API in `moxi_sessions.api` (interface 3 is 2
plus `retention()`; interface 4 is 3 plus the list of sessions, `sessions_list`;
interface 5 is 4 plus `session_facts`, which names sessions asked for by key; interface 6
is 5 plus the archive folders, `corpus` and `find`'s `include_archives`; interface 7 is 6
plus `writer`, who wrote a message, `opening`, what it opens with, and `cut_local`,
the local-path cut; interface 8 is 7 plus the ordered harness roots `roots()`,
`HarnessRoot`, `cowork_dirs()`, `session_of()`, `held_in` on listings and rows,
reading a root handed in by its kind, Grok Build's reader and test builder, and
`SkillLoad` and `SKILL_LOAD_VERSION`; interface 9 is 8 plus `turn_end` and
`TurnEnd`; interface 10 is 9 plus the `unmapped` record kind, `Unmapped`; interface
11 is 10 plus Muse Code's full record mapping, `muse.CHECKED_VERSIONS` and
`testing.MuseSession`; interface 12 is 11 plus the cut list, `make_cut_list` and
`find_markers`, and `named_under`, the roots a tool call reaches; interface 13 is 12
with Grok's and Muse's readers put right, and no new name; interface 14 is 13 plus
`named_under`'s `exceptions` and `strict`, `changed_env`, the variables a call changes,
and `find_loopback`, the loopback origin a text names; interface 15 is 14 with
Antigravity's prompts, answers, tool calls and tool outputs read as such, and no new
name; interface 16 is 15 plus uploads: `upload_files`, `uploads()`, `remove_upload`,
`formats()`, the format contract and the entry-point groups `moxi.sessions.formats` and
`moxi.sessions.stored`; interface 17 is 16 plus `check_cut_list`, how a cut list's
entries check out now; interface 18 is 17 plus the cloud sessions' list, `cloud_add`,
`cloud_sessions` and `cloud_pull`; interface 19 is 18 plus `ended_tasks` and `ended_subagent`,
a Claude Code subagent's end as a hook reads it, `Subagent.plugin_steered`, whether a
plugin started a subagent, `cut_list_holds`, whether a cut list holds a session, and
`copy_cut_session`, a cut session copied for its harness to resume; interface 20 is 19
plus a prompt typed while the agent worked read as the person's message, and
`Message.sent`; interface 21 is 20 plus Grok Build's and Muse Code's helpers listed under
their session, `ToolCall.context_tokens`, `last_context` and `first_context`, the
newest and first size a source gives, and GitHub Copilot CLI as a harness, a helper's
lines read as its own source and `helpers=True` on `records` and `records_since`;
interface 22 is 21 plus `save_description` and `descriptions`, one short line kept for a
session; interface 23 is 22 plus the `chat` harness, `ChatSession` and app-qualified
chat ids), the verb
`moxi sessions`, whose `upload` reads export files into
sessions' own upload store, a setup that prints how long each harness keeps its
transcripts, and, with the `ui` extra, a page in the browser UI shell that lists the
sessions and shows one session's last turns, and a block other pages may place for that
view. With the `secrets` extra, `moxi sessions read` redacts what it prints, and a
session's description is redacted before it is kept and as it is read. With the
`turns` extra, turns enforces sessions' transcript-read guard, off until its switch
turns it on. With the `projects` extra and the `ui` one, the page
server folds the sessions into projects, and the `project-facts` component reports them
on the Projects page. With the `connector` extra, the public MCP host serves
`list_sessions` and `read_session` to the Claude apps, every text through secrets' chat
redaction. With `cloud.enabled` on, the `cloud` timer pulls the transcripts of the cloud
Claude Code sessions on its list into a store sessions reads like a Claude Code folder;
with the `connector` extra, a chat's session id given to `startup` joins the list and
the session `startup` was given before is pulled at once.
With the `comms` extra, comms' queue owner is told when a pull couldn't be shown to have
used no model, which stops every pull.
"""

INTERFACES = frozenset({2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21,
                        22, 23})
API = "moxi_sessions.api"
CLI = "moxi_sessions.cli:main"
SUMMARY = ("Read each harness's own session records in one shape: find a session and its "
           "subagents, list a root's sources, read records forward or back.")
SHORT_SUMMARY = "reads each harness's session records"
OPTIONAL = {
    "ui": "The sessions page in the browser UI shell: the list of sessions with its "
          "filters and find field, one session's last turns and its subagents, and the "
          "window block other pages place.",
    "secrets": "Redaction for `moxi sessions read`: each message and tool call line passes "
               "through secrets' credentials and broad sets before it is printed. Without "
               "it the read prints as written and says so. A session's description passes "
               "through the same sets before it is kept and each time it is given.",
    "turns": "The transcript-read guard: turns refuses an agent's Read, Grep, Glob or shell "
             "read of a harness transcript and points it to `moxi sessions read`, once "
             "guard.transcript_read is on.",
    "connector": "The session list and transcript reads in the Claude apps, text chat and "
                 "voice mode, through the public MCP host: list_sessions and "
                 "read_session, every text through secrets' chat redaction; it brings "
                 "the secrets extra with it, and while secrets can't redact each tool "
                 "refuses.",
    "projects": "Sessions by project on the Projects page: each project's sessions active "
                "recently and this week, its last activity, and the folders worked in "
                "this week that are no project. A cloud copy's checkout is looked for "
                "first in the projects' roots. Needs projects' read API at interface 2.",
    "comms": "The notice that Moxi stopped copying cloud sessions, sent to comms' queue "
             "owner. Without it `moxi doctor sessions` and `moxi sessions cloud list` say "
             "so. Needs comms' API at interface 5.",
}
GATED = {}
#: The send-only name the notice goes under, through comms' teller.
RESERVED_NAMES = ["sessions"]
INTERNAL_ENV = {}
SETTINGS = "settings.toml"
#: Refuses a negative `cloud.keep_days` when the config file is written.
CONFIG_CHECK = "moxi_sessions.settings:check_text"
#: The switches an install settles. A new install leaves each off without asking, the list
#: it ends with names them, and `moxi config set sessions KEY true` turns one on. Each
#: text says what its switch does, and names it in the list where its setting has no
#: `label`.
QUESTIONS = {
    "guard.transcript_read": "the transcript-read guard (refuse an agent's Read, Grep, "
                             "Glob or shell read of a harness transcript and point it to "
                             "moxi sessions read; turns enforces it)",
    "cowork.enabled": "read Claude Desktop's local Cowork sessions where Desktop keeps "
                      "them",
    "cloud.enabled": "pull the transcripts of the cloud Claude Code sessions Moxi learns "
                     "of into a store on this machine, on a timer",
}
#: Prints each harness's transcript retention; asks nothing and changes nothing.
SETUP = "moxi_sessions.setup:setup"
SEGMENT = None
# The announcement's version, and the optional names it declares. sessions keeps one
# bounded copy of ended Claude Code shell tails because their temporary output files can
# disappear before the transcripts that name their end, and the upload store with its
# record, the sessions a user uploaded, which may exist nowhere else. With cloud.enabled on,
# it keeps the list of cloud Claude Code sessions and the store of their pulled
# transcripts, which nothing rebuilds: the cloud may no longer hold what a copy holds, and
# the stop that holds every pull until a person ends it (moxi_sessions.cloudstop). Its
# doctor rows check each harness's root, report retention, those stores and the uploads,
# say whether the transcript-read guard is on and enforced, and check the cloud pulls.
# The descriptions other modules save, one line per session (moxi_sessions.descriptions),
# are kept too, since no transcript holds them; the core's doctor checks that store.
# It speaks schema 6, which adds the `cloud` timer's words for a person (`title` and
# `purpose` in `TIMERS`).
ANNOUNCES = 6
STORES = {
    "older-sessions": {"root": "state", "path": "archived.db", "kind": "sqlite",
                       "private": True, "retention": "keep", "rebuildable": True,
                       "lazy": True},
    "descriptions": {"root": "state", "path": "descriptions.db", "kind": "sqlite",
                     "private": True, "retention": "keep", "rebuildable": False,
                     "lazy": True},
    "shell-tails": {"root": "state", "path": "shell-tails.jsonl", "kind": "jsonl",
                    "private": True, "retention": "8M", "rebuildable": False,
                    "lazy": True},
    "cloud": {"root": "data", "path": "cloud", "kind": "dir", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "cloud-list": {"root": "state", "path": "cloud.json", "kind": "file", "private": True,
                   "retention": "keep", "rebuildable": False, "lazy": True},
    "cloud-stop": {"root": "state", "path": "cloud-stop.json", "kind": "file",
                   "private": True, "retention": "keep", "rebuildable": False,
                   "lazy": True},
    "uploads": {"root": "data", "path": "uploads", "kind": "dir", "private": True,
                "retention": "keep", "rebuildable": False, "lazy": True},
    "uploads-record": {"root": "state", "path": "uploads.json", "kind": "file",
                       "private": True, "retention": "keep", "rebuildable": False,
                       "lazy": True},
}
#: The pull of every due cloud session, while `cloud.enabled` is on.
TIMERS = {"cloud": {"command": "moxi-sessions-cloud", "args": ["--due"], "every": "5m",
                    "switch": "cloud.enabled",
                    "title": "Cloud sessions pull",
                    "purpose": "Copies the transcripts of your cloud Claude Code sessions "
                               "onto this machine every five minutes.",
                    "doc": "pull the transcripts of the due cloud Claude Code sessions "
                           "into the store"}}
DOCTOR = "moxi_sessions.doctor:rows"
#: sessions' page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_sessions.page:PAGE"
#: The page, which lists the sessions at the empty route and shows one session at the
#: route that names it (`<harness>/<session>`, or `claude/<session>/<agent>` for a Claude
#: Code subagent), and the window block, that one session's view placed by attributes.
#: `project-facts`, which draws nothing, reports each project's sessions to the Projects
#: page; without projects its route answers `off` and it reports nothing.
#: `session-facts`, which draws nothing either, tells Home the name typed in the harness for
#: each of the newest sessions, by session claim, for the rows that draw sessions.
#: The page's `phone_needs` says it is a page for a paired phone, and lists the other
#: modules its phone screen is made of: turns, whose reads and acts are all that screen
#: holds.
COMPONENTS = {
    "page": {"script": "page.js", "title": "Sessions", "contract": 1, "place": "page",
             "group": "daily", "order": 20, "phone_needs": ["turns"],
             "doc": "The list of sessions, and one session's last turns and its subagents"},
    "window": {"script": "window.js", "title": "Session", "contract": 1, "place": "block",
               "doc": "One session's last turns, or the records around a moment, with a "
                      "link that opens it in the sessions page; it sends moxi-window-state, "
                      "{state, line}, when the transcript's state changes",
               "attributes": {
                   "harness": {"type": "enum",
                               "values": ["claude", "codex", "opencode", "muse", "grok",
                                          "antigravity", "pi", "copilot", "chat"],
                               "required": True, "doc": "the harness that wrote the session"},
                   "session": {"type": "string", "required": True,
                               "doc": "the harness's own session id (a Codex thread id)"},
                   "agent": {"type": "string",
                             "doc": "a subagent's id: opened under its parent session for "
                                    "Claude Code, Muse Code and Copilot CLI, and as the "
                                    "session for a harness whose subagents are sessions of "
                                    "their own"},
                   "archived": {"type": "bool",
                                "doc": "look in archive folders too when no live folder has "
                                       "the session"},
                   "at": {"type": "string",
                          "doc": "a moment in epoch seconds: the block shows the records "
                                 "around it, the nearest marked, in place of the last "
                                 "turns"},
                   "kind": {"type": "enum", "values": ["user", "assistant", "tool", "result"],
                            "doc": "with at, the kind of record the moment is, which wins "
                                   "among records as near"},
               }},
    "project-facts": {"script": "project-facts.js", "title": "Sessions",
                      "doc": "Each project's sessions active recently and this week, and "
                             "the folders worked in this week that are no project, for the "
                             "Projects page",
                      "contract": 1, "place": "inline",
                      "attributes": {"projects": {"type": "string",
                                                  "doc": "the projects the page holds, JSON"},
                                     "open": {"type": "string",
                                              "doc": "the key of the opened project"}}},
    "session-facts": {"script": "session-facts.js", "title": "Sessions",
                      "doc": "The name typed in the harness for each of the newest "
                             "sessions, by session, for Home",
                      "contract": 1, "place": "block", "home": True, "home_as": "facts",
                      "about": "session", "order": 30},
}

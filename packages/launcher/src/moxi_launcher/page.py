"""The launcher's page server: the routes it answers, declared as data.

    GET  /api/accounts  each listed account (configured or implicit) by id, harness,
                        name, default and configured flags, with its stored sign-in
                        state from usage when usage offers interface 15 and a read is
                        stored (null otherwise)
    GET  /api/agent-names
                        each project preset's comms name sequence in order through one
                        past the next, and each seat preset's held state, from one comms
                        read; empty without comms. With `project` or `name`, the names of
                        a project preset as the side sheet has it, saved or not
    GET  /api/agents    every agent: each seat preset, each name a project preset starts,
                        each name a launch carried and each agent project, one row per
                        name, running first
    GET  /api/agents-dir
                        where New agent would make an agent its own folder: whether
                        projects can (interface 4), the agents folder, whether it is
                        there, and why it can't be used now; makes nothing
    GET  /api/catalog   the rows a launch may set on this install, per harness, as the
                        UI shell's form reads them
    POST /api/child-attachment
                        one defaults, seat or project attachment saved or detached
    POST /api/child-preset
                        one top-level user child definition written
    POST /api/child-preset-remove
                        one top-level user child definition removed
    GET  /api/cloud-notes
                        the notes a cloud start at a project or a folder may pick, as
                        cloud's `notes_choices` gives them; not the gateway's
    POST /api/cloud-start
                        a cloud session started through cloud's start API, for a link
                        the user opens on claude.ai, with the notes picked: cloud's
                        lines, then the link or cloud's refusal; nothing goes in the
                        launch log
    GET  /api/ended     the count of sessions ended since an ISO time and the newest 100
                        ends, one per session id and excluding sessions now running
    GET  /api/events    the stream; topics `sessions`, `launches`, `running` and `queue`
    GET  /api/form      the value of each row a launch takes from the shipped defaults,
                        `[defaults]` and at most one preset, for one harness: what the
                        launch form shows when a preset is chosen; the command a
                        launch of that harness composes in each place it may run; and,
                        for a harness with several listed accounts, each by name with
                        the one the launch gets unless another is picked
    GET  /api/last      what the newest launch of a seat, a project or a folder was
                        asked for beyond its preset and the defaults: the values a
                        new launch there starts filled with
    POST /api/launch    the launch a ticket was issued for, run as a detached job (202)
    GET  /api/launches  the launch log, newest first, paged by `limit` and `before`; with
                        `request`, the one launch a page launch's 202 points to
    GET  /api/name      the session name a launch of the form would take from its name
                        template, or from a template being edited, with what saving
                        that template would write
    POST /api/new-agent one agent made with its own folder: the folder under the agents
                        folder, its project of kind `agent` and its seat preset, with
                        the `start_text_off` the body gives, or the refusal with what
                        stays of what was made
    GET  /api/places    where this user last launched: a project or a folder each, newest
                        first, and whether a launch here may name a project; with
                        projects every projects row and its kind, with notes every inbox
                        one-off
    POST /api/preset    one seat or project preset written: the rows set and cleared,
                        refused when the table changed on disk since the page read it
    POST /api/preset-remove
                        one seat or project preset taken out of the presets file
    GET  /api/presets   seats, project presets, child summaries and attachments, checked
    POST /api/preview   what a launch would start, its refusals, and a ticket to launch it
    GET  /api/queue     the run queue's rotation entries and jobs (running, waiting in pick
                        order, last ended), from `queue list`'s data, with each job's
                        terminal and hold notices' owner, copies and resolution state,
                        each running job's place in the command count, and the count's
                        numbers
    POST /api/queue-hold
                        hold a waiting or continuing queued job by hand
    GET  /api/queue-job one queued job's settings, brief, runs, hand-offs and events
    POST /api/queue-release
                        release a held queued job back to its waiting group
    POST /api/queue-remove
                        remove a waiting, continuing or held queued job
    POST /api/queue-tick
                        run one queue tick now, asking every eligible entry afresh
    GET  /api/recent    the request of one launch `/api/recents` lists, resolved as a
                        launch of it would be now: what it would run, or why it can't
                        run again
    GET  /api/recents   the launches of a seat, a project or a folder that can be run
                        again, newest first, one for each request
    POST /api/resume    a past session resumed: a slot one as a detached job (202), a
                        terminal one answered with the command to copy
    GET  /api/run-sessions
                        sessions launched by units' runs in the last seven days
    GET  /api/running   the launches running now, as Home's Sessions row reads them; the
                        one route the gateway reaches
    GET  /api/runs      runs and their events: one run, one launch's, or the newest
    GET  /api/sessions  the past-sessions list, as `moxi launcher sessions` gives it;
                        with `actor`, only that actor's launches, and with
                        `with_session`, only launches known by a session id; with `recent`,
                        Home's ten sessions by activity, omitting `exclude`'s pin keys; with
                        `session` or `request`, each asked alone, the one entry that
                        session id or launch belongs to
    POST /api/start-count
                        what a launch not saved yet would get at its start, as turns
                        counts it, with the start texts `off` names switched off: its
                        total, room, rows and the person's own instruction files, and an
                        id that counts it again without asking the packages; starts and
                        writes nothing; not the gateway's
    GET  /api/start-texts
                        the start texts a launch's switches can take away, from turns'
                        start plan, and what `[defaults]` leaves out; asks no package;
                        not the gateway's
    GET  /api/state     a session's state, or the state of every live launch
    GET  /api/targets   where a launch may run now: each slot with whether it is free and
                        which launch took it, whether a new slot can be made, and the
                        choice a launch starts with
    POST /api/title     keep a title for a launch's session, shown over its name, or
                        clear it with an empty one

**The page server only translates requests.** Every key a body may carry and every key an
answer sends is declared here at every depth, so loopback refuses an undeclared key coming
in and cuts one going out. A launch request's `values` are catalog keys, while
`leave_out` also accepts `child.NAME`: the table is built from the launcher's catalog and both harnesses' when this module
is imported. A request carries the whole form: each field showing a value in `values`,
each field shown empty in `leave_out`, since a body holds no null; `filled` names the
fields whose value the page filled in from an earlier launch. A map
whose keys aren't fixed (a preset's values, an event's detail) goes as rows or as JSON
text. No answer carries a value from an environment or a launch's recorded environment. A
preview's argv and first turn may hold the brief, and are marked `redact`, and paths are
marked `path`. `/api/last` and `/api/recent` hand back values an earlier launch was asked
with, and `/api/recents` and `/api/recent` the start of its brief and the brief, each
marked `redact`; none of the three is open to the gateway. The launch log's own routes
carry no recorded value and no brief. `/api/running` is the gateway's, so the phone's Home
can read it: it sends no path (a launch's folder goes as its last segment, a name) and
marks the text of a session's latest message `redact`.

The page server's assets are what the repository's web build writes from
`packages/launcher/web/` into this package's `web/` folder: the script of each component
the announcement declares, committed with their sources. The launcher has no panel of its
own: its components are placed on Home and on other modules' pages.

The browser UI shell starts the page server on the first request for one of the launcher's
scripts or routes, and loopback stops it when it has been idle. Only that server and loopback's export command
import this module, each in a process of its own: nothing in the launcher's announcement,
API, CLI or console scripts does. The launcher's distribution doesn't require ui, which
comes with the `ui` extra, so this module reaches loopback, ui's page-server base, only
through `moxi.modules.load("ui", ...)` and raises `ImportError` when that fails.
"""

from __future__ import annotations

from moxi import modules

# keep-sorted start
from . import catalog
from . import children
from . import names
# keep-sorted end

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"the launcher's page server needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

Out, Field = lb.Out, lb.Field

#: The most rows a paged read answers with, and how many it gives when `limit` is left out.
LIMIT_MAX = 200
LIMIT = 50
#: The longest id or time a query takes, in characters.
QUERY_MAX = 128
#: The longest folder and the longest name template a query takes, in characters.
PATH_MAX = 4096
TEMPLATE_MAX = 512
#: The most names only the launch log knows one `/api/agents` read gives.
AGENTS_MAX = 100_000


def _text(*, nullable: bool = False, mark: str | None = None) -> Out:
    return Out("string", mark=mark, nullable=nullable)


def _texts(mark: str | None = None) -> Out:
    return Out("list", items=Out("string", mark=mark))


def _table(*, nullable: bool = False, **items: Out) -> Out:
    return Out("table", items=items, nullable=nullable)


#: How a read stands: `state` is `up` or `error`; `detail` says why when it is `error`.
STANDING = {"state": _text(), "detail": _text(nullable=True)}

#: A refusal, as the launcher words it: its short code, the row at fault if one is, what is
#: wrong and what to do instead.
REFUSAL = _table(code=_text(), row=_text(nullable=True), problem=_text(), hint=_text())

#: One listed account, as Home's launch box reads it: its stable id, harness, display
#: name, whether it is the harness's default and configured (false for an implicit
#: single-account harness), and its stored sign-in state from usage (`signed-in`,
#: `signed-out`, `unknown`, or null when usage is absent or no read is stored), with
#: the stored reason when known.
ACCOUNT = _table(
    id=_text(), harness=_text(), name=_text(),
    default=Out("bool"), configured=Out("bool"),
    signin_state=_text(nullable=True),
    signin_reason=_text(nullable=True),
)
ACCOUNTS = {**STANDING, "accounts": Out("list", items=ACCOUNT)}

#: One catalog row as the UI shell's form reads it. `default` and `value_items` are the
#: shipped default spelled as the command line spells it; `flag` is the launcher's option.
#: A row this install doesn't offer is `needs_absent`, with `note` saying why.
#: `group`, `sub` and `label` say where the launch options draw the row and what they call
#: it; `danger` lists its values that can hurt, and `asks_less` the marks of those that ask
#: less (`*` for a row nobody judged; null for a row a preset can't set); `carry` is false
#: for a row never filled
#: from an earlier launch; `modes` names the commands the row composes into, none for a
#: launcher row. `shown` is false for a row to leave undrawn here: one this install
#: doesn't offer, or one drawn only with a module that is absent. `typed` is false for a
#: row that takes only its listed values here, the module its typed values need absent.
#: `needs_absent`, `shown` and `note` answer for a launch on a target no mode names its own
#: `links` for; `targets` holds, by launch target, each target's answer that differs.
FIELD = _table(
    name=_text(), type=_text(), doc=_text(),
    default=_text(nullable=True),
    value_items=Out("list", items=Out("string"), nullable=True),
    values=Out("list", items=Out("string"), nullable=True),
    items=_text(nullable=True),
    flag=_text(nullable=True),
    since=_text(nullable=True),
    repeatable=Out("bool"), optional_value=Out("bool"), hidden=Out("bool"),
    posture=Out("bool"),
    requires=_text(nullable=True),
    needs_absent=Out("bool"),
    note=_text(nullable=True),
    group=_text(nullable=True), sub=_text(nullable=True), label=_text(),
    danger=_texts(), asks_less=Out("list", items=Out("string"), nullable=True),
    carry=Out("bool"), modes=_texts(),
    shown=Out("bool"), typed=Out("bool"), not_yet=_texts(),
    targets=Out("table", items=_table(needs_absent=Out("bool"), shown=Out("bool"),
                                      note=_text(nullable=True))),
)

#: A harness's generated child form; null for a harness that runs no children.
CHILD_FIELDS = _table(
    nullable=True,
    definition_fields=Out("list", items=FIELD),
    attachment_fields=Out("list", items=FIELD),
    report_fields=Out("list", items=FIELD),
    table_fields=Out("list", items=FIELD),
    list_forms=Out("list", items=FIELD),
    rows_by_start=_table(fork=Out("list", items=FIELD),
                         fresh=Out("list", items=FIELD)),
)

#: Per harness, the rows a launch may set and its child form; `child_keys` holds the
#: fields of every key a child preset takes, of its report, its tables and its list forms,
#: the same for every harness (null when the catalog can't be read).
CATALOG = {**STANDING,
           "harness_names": Out("table", items={name: _text()
                                                  for name in catalog.HARNESSES}),
           "harnesses": Out("list", items=_table(
               name=_text(), fields=Out("list", items=FIELD), child=CHILD_FIELDS)),
           "child_keys": _table(nullable=True, definition_fields=Out("list", items=FIELD),
                                report_fields=Out("list", items=FIELD),
                                table_fields=Out("list", items=FIELD),
                                list_forms=Out("list", items=FIELD))}

#: One value a preset sets: a list row's in `items`, any other's in `value`, spelled as
#: the command line spells it. A preset's inline brief or instructions is named, never
#: sent: both are null.
PRESET_VALUE = _table(name=_text(), value=_text(nullable=True),
                      items=Out("list", items=Out("string"), nullable=True))
CHILD_ATTACHMENT = _table(name=_text(), values=Out("list", items=PRESET_VALUE))
#: `listed`: whether the lists of agents and setups show the preset
#: (`presets.Presets.is_listed`); every preset is sent, listed or not.
PRESET = _table(kind=_text(), name=_text(), harness=_text(nullable=True),
                values=Out("list", items=PRESET_VALUE),
                children=Out("list", items=CHILD_ATTACHMENT), listed=Out("bool"))
CHILD_PRESET = _table(
    name=_text(), origin=_text(), user=Out("bool"), shadows=_text(nullable=True),
    **{"from": _text(nullable=True)}, attachments=Out("int"),
    values=Out("list", items=PRESET_VALUE), copy=Out("list", items=PRESET_VALUE),
    edit=Out("list", items=PRESET_VALUE),
)
#: One thing wrong with a preset, or with the file (`where` is `file`); `child`, present
#: only on a child's problem, names the child preset at fault.
PROBLEM = _table(where=_text(), key=_text(nullable=True), problem=_text(), hint=_text(),
                 code=_text(), level=_text(), child=_text(nullable=True))
PRESETS = {**STANDING, "presets": Out("list", items=PRESET),
           "children": Out("list", items=CHILD_PRESET),
           "default_children": Out("list", items=CHILD_ATTACHMENT),
           "problems": Out("list", items=PROBLEM)}

#: One name in a project preset's comms name sequence: its name, its state (`running`,
#: `taken`, `next` or `then`, and in `asked` `free` past `then`) and its source (`lead`,
#: `associated` or `pattern`).
AGENT_NAME = _table(name=_text(), state=_text(), source=_text())
#: One project preset's name sequence, in order through one free name past `next`.
PROJECT_NAMES = _table(preset=_text(), next=_text(), then=_text(),
                       names=Out("list", items=AGENT_NAME))
#: One seat preset that sets `identity`, and whether a live session holds it (`running`),
#: comms refuses it otherwise (`taken`), or it is `free`.
SEAT_NAME = _table(preset=_text(), identity=_text(), state=_text())
#: The names of the project preset a query's `project` and `name` describe, saved or not:
#: the project's own list (its first name and associated agents), the pattern's first
#: name after it, and on through `then`. `project` is the key of the
#: project the names come from, null when the preset names none or projects doesn't know
#: it.
ASKED_NAMES = _table(project=_text(nullable=True), next=_text(), then=_text(),
                     names=Out("list", items=AGENT_NAME))
#: The project presets' name sequences and the seat presets' held states, from one comms
#: read. `comms` is false without comms, when `projects` and `seats` are empty. `checked`
#: is true when comms answered, false when the launcher's own running launches stood in.
#: `asked` answers a query naming `project` or `name`, when `projects` and `seats` are
#: empty; it is null otherwise.
AGENT_NAMES = {**STANDING, "comms": Out("bool"), "checked": Out("bool"),
               "projects": Out("list", items=PROJECT_NAMES),
               "seats": Out("list", items=SEAT_NAME),
               "asked": Out("table", items=ASKED_NAMES.items, nullable=True)}
#: One agent of `/api/agents`: a name something starts. `settings` is the source its
#: settings come from (`seat`, `preset`, `log` or `agent`) and `sources` every source that
#: names it, in that order; `seat` the seat preset's name and `presets` each project preset
#: that starts it, with its project. Its place is `project_key` and `cwd`; `works` is `own`
#: (its own agent project), `project`, `folder` or null, and `folder_missing` that its
#: folder is gone. `running` is how many live launches carry the name, `open` the newest
#: one's request id and `session` its claim, `<harness>/<session id>`; `last_started` and
#: `last_request` are its newest launch's, and `again` is the request id of the newest
#: launch under the name that the reader may run again, or null.
AGENT = _table(name=_text(), settings=_text(), sources=_texts(), seat=_text(nullable=True),
               seats=_texts(),
               presets=Out("list", items=_table(name=_text(), project=_text(nullable=True))),
               project_key=_text(nullable=True), cwd=_text(nullable=True, mark="path"),
               works=_text(nullable=True), folder_missing=Out("bool"),
               harness=_text(nullable=True), running=Out("int"), open=_text(nullable=True),
               session=_text(nullable=True), last_started=_text(nullable=True),
               last_request=_text(nullable=True), again=_text(nullable=True))
#: The agents, running first: `total` counts every one, `more` the names only the launch
#: log knows that `limit` left out; `projects` is whether projects was read, and `unread`
#: says which source could not be read.
AGENTS = {**STANDING, "agents": Out("list", items=AGENT), "total": Out("int"),
          "more": Out("int"), "projects": Out("bool"),
          "unread": _text(nullable=True, mark="scrub")}

#: Where New agent would make an agent its own folder. `own_folder` is whether projects is
#: here and speaks interface 4 (false, with the rest empty, while it is absent, older or
#: won't load); `path` is the agents folder, null while none is set; `exists` whether it is
#: there; `problem` and `hint` why it can't be used now and what to do, null when it can.
AGENTS_DIR = {**STANDING, "own_folder": Out("bool"), "path": _text(nullable=True, mark="path"),
              "exists": Out("bool"), "problem": _text(nullable=True, mark="scrub"),
              "hint": _text(nullable=True, mark="scrub")}
#: The most names a list of start texts switched off takes.
START_TEXTS_MAX = 256
#: The start texts a launch goes without, by name, as a body gives them.
START_TEXT_NAMES = Field("list", required=False, max=START_TEXTS_MAX,
                         items=Field("string", max=PATH_MAX))
#: New agent's own folder as the page asks for it: the agent's name, and the start texts
#: it goes without, saved as its seat preset's `start_text_off` where given, an empty
#: list too.
NEW_AGENT = {"name": Field("string", max=QUERY_MAX), "start_text_off": START_TEXT_NAMES}
#: What New agent's own folder came to: `refused`, or null when it was made; `name` as
#: asked; `path` the agent's folder, null when refused; `left` a sentence for each thing a
#: refusal after the folder was made leaves; `warnings` what the add went ahead without.
NEW_AGENT_MADE = {"refused": Out("table", items=REFUSAL.items, nullable=True),
                  "name": _text(), "path": _text(nullable=True, mark="path"),
                  "left": _texts(mark="scrub"), "warnings": _texts(mark="scrub")}

#: One row of the launch form as the layers fill it, spelled as a preset's value is:
#: `source` is `shipped`, `defaults` or `preset`. A brief or standing instructions that
#: `[defaults]` or the preset writes inline is `withheld`, its text not sent.
FORM_ROW = _table(name=_text(), value=_text(nullable=True),
                  items=Out("list", items=Out("string"), nullable=True),
                  source=_text(), withheld=Out("bool"))
#: One account the launch form offers for its harness: its id, the name a person knows it
#: by, the marks beside it (`default`, `from preset`, `from [defaults]`, `unlisted, from
#: preset`), and whether the launch gets it unless another is picked (`chosen`). An unlisted
#: folder a preset pins is offered under an empty id and name, its folder in `folder`; an
#: id a preset pins that the list doesn't hold is offered as itself, marked `not listed`.
FORM_ACCOUNT = _table(id=_text(), name=_text(), marks=_texts(),
                      chosen=Out("bool"), folder=_text(nullable=True, mark="path"))
#: The command a launch of the form's harness composes when it runs in `target`, one of
#: the names a catalog row's `modes` holds (null where such a launch is refused), and the
#: row values that mode fixes for `target`, spelled as a preset's values are.
FORM_MODE = _table(target=_text(), mode=_text(nullable=True),
                   fixed=Out("list", items=PRESET_VALUE))
#: One value an earlier launch's own request gave, spelled as a preset's value is.
HANDED = _table(name=_text(), value=_text(nullable=True, mark="redact"),
                items=Out("list", items=Out("string", mark="redact"), nullable=True))
#: The comms identity a form drawn for `harness` fills with: the name the newest launch of
#: that harness bound, made `at`, retired or not; else the default, with a null `at`.
#: `refused` is comms' refusal of a launch under that name (a retired name's among them),
#: null when it lets one through. `note` says a live session holds the same name in a
#: project scope, null when none does.
LAST_IDENTITY = _table(harness=_text(), identity=_text(), at=_text(nullable=True),
                       refused=Out("table", items=REFUSAL.items, nullable=True),
                       note=_text(nullable=True))
#: The newest launch of the key asked for: when it was made, its harness, and each value
#: its own request gave for a row that may be filled from an earlier launch but the comms
#: identity and scope, which `identities` gives for each harness that has one. `at` and
#: `harness` are null, and `values` empty, when the key has no such launch.
LAST = {**STANDING, "at": _text(nullable=True), "harness": _text(nullable=True),
        "values": Out("list", items=HANDED), "identities": Out("list", items=LAST_IDENTITY)}

#: An earlier launch that can be run again: `head` is the start of its brief, else its
#: model and effort, else its harness; `target` and `slot` say where it ran.
RECENT_LAUNCH = _table(request_id=_text(), at=_text(), head=_text(mark="redact"),
                       target=_text(), slot=_text(nullable=True))
RECENTS = {**STANDING, "recents": Out("list", items=RECENT_LAUNCH)}
#: The request an earlier launch was made with, for the place a launch takes now: a
#: body of `/api/preview`, its `values` spelled as rows.
RECENT_REQUEST = _table(nullable=True, seat=_text(nullable=True),
                        project_preset=_text(nullable=True),
                        values=Out("list", items=HANDED), leave_out=_texts(),
                        off_posture=Out("bool"))
#: What that request runs now: its harness, model and effort, the brief it reads, where
#: it starts, and the rows of it off their posture default, holding a danger value, and
#: left out because this install no longer offers them.
RECENT_SHOWS = _table(nullable=True, harness=_text(), model=_text(nullable=True),
                      effort=_text(nullable=True), prompt=_text(nullable=True, mark="redact"),
                      cwd=_text(nullable=True, mark="path"),
                      project_key=_text(nullable=True), off_posture=_texts(),
                      danger=_texts(), not_offered=_texts())
#: One earlier launch run again: `request`, `shows` and the version of that resolution,
#: or, when it can't run again, a refusal.
RECENT = {**STANDING, "request": RECENT_REQUEST, "shows": RECENT_SHOWS, "resolution": _text(nullable=True),
          "refused": Out("table", items=REFUSAL.items, nullable=True)}

#: The launch form for one harness: the harness drawn, the value of each row offered for
#: it, or, when the preset can't be laid for that harness, no rows and the refusal.
#: `modes` has one entry per value of the `target` row, in the row's order, for a launch
#: under the comms name the query's `identity` gives. `accounts` holds the harness's listed
#: accounts when it has more than one, else none: a launch then has no account to pick.
#: `form_version` names the saved launch inputs that filled the rows.
FORM = {**STANDING, "harness": _text(), "rows": Out("list", items=FORM_ROW),
        "modes": Out("list", items=FORM_MODE),
        "accounts": Out("list", items=FORM_ACCOUNT),
        "form_version": _text(nullable=True),
        "refused": Out("table", items=REFUSAL.items, nullable=True)}

#: One launch log row, cut to what the page shows: none of its argv, environment or brief,
#: none of its process facts, and of its recorded values only three. `name` is what the
#: launch is called wherever it is listed (`names.shown`); `harness_name` is the name a
#: person knows its harness by (`moxi.harnesses.display_name`); `model` and `effort` are the
#: values it was launched with, as `/api/running` sends them, null where it set none. `run`
#: is its run as `moxi launcher log` reads it (`listing.run_state`): `running`, `ended`,
#: `gone` (its process went with no end written) or `-` (not known yet, or a failed row's),
#: null when it could not be read. `again` is true when the reader may run that launch
#: again from Home's box (`pagehandlers.made_again`): one they made that did not fail, is
#: no relaunch, resume or fork, did not work in a scratch folder and recorded its sources.
LAUNCH = _table(
    request_id=_text(), created_at=_text(), updated_at=_text(), actor=_text(),
    harness=_text(), harness_name=_text(), target=_text(), state=_text(),
    reason=_text(nullable=True), posture=_text(), stale=Out("bool"),
    preset_kind=_text(nullable=True), preset_name=_text(nullable=True),
    slot=_text(nullable=True), cwd=_text(mark="path"), project_key=_text(nullable=True),
    identity=_text(nullable=True), scope=_text(nullable=True), name=_text(),
    model=_text(nullable=True), effort=_text(nullable=True),
    session_id=_text(nullable=True), relaunch_of=_text(nullable=True),
    resume_of=_text(nullable=True), run=_text(nullable=True), title=_text(nullable=True),
    again=Out("bool"),
)
#: With `request`, `launches` holds that launch's row once it is written, and `refused`
#: the refusal of a page launch that was refused before its row was; `why` is the sentence
#: recorded for that launch's failure, null for a row that did not fail or recorded none;
#: `slot_made` is true when slots made a new slot for that launch because none was free
#: (always false without `request`).
LAUNCHES = {**STANDING, "launches": Out("list", items=LAUNCH),
            "refused": Out("table", items=REFUSAL.items, nullable=True),
            "why": _text(nullable=True, mark="redact"), "slot_made": Out("bool")}

#: Ended sessions since the requested time, with the newest ends named for Home's feed.
ENDED = {"count": Out("int"), "items": Out("list", items=_table(
    at=_text(), harness=_text(), name=_text(), request_id=_text(), session_id=_text(),
))}

#: One entry of the past-sessions list. `live` is null when it could not be read;
#: `project_key` is null for a launch in a folder alone; `parked` is the slot an open
#: park entry keeps for the session, null when none does. `name` is what the launch is
#: called wherever it is listed (`names.shown`) and `title` the title the user gave its
#: session, null for none. `last_at` is when the newest message of its session's
#: transcript was written (`joiner.transcript_facts`), and `typed_name` the name typed
#: in its last turn, each null when unknown. `scope` is its recorded Comms scope.
PAST = _table(
    request_id=_text(), created_at=_text(), harness=_text(), target=_text(),
    slot=_text(nullable=True), cwd=_text(mark="path"), project_key=_text(nullable=True),
    actor=_text(), identity=_text(nullable=True),
    state=_text(), session_id=_text(nullable=True), live=Out("bool", nullable=True),
    resumable=Out("bool"), why=_text(nullable=True), hint=_text(nullable=True),
    unread=_text(nullable=True), held_by=_text(nullable=True),
    resume_of=_text(nullable=True), relaunch_of=_text(nullable=True),
    parked=Out("int", nullable=True), name=_text(), title=_text(nullable=True),
    last_at=_text(nullable=True), scope=_text(nullable=True), typed_name=_text(nullable=True),
)
#: With `session`, asked alone, `sessions` holds the one entry that id belongs to, the
#: newest launch that holds it, or nothing when no launch does.
SESSIONS = {**STANDING, "sessions": Out("list", items=PAST)}

#: A run as a session's state shows it.
RUN_LINE = _table(run_id=_text(), kind=_text(), mode=_text(), state=_text(),
                  outcome=_text(nullable=True), word=_text(nullable=True),
                  detail=_text(nullable=True), created_at=_text(), updated_at=_text())
_RUN_LINE_OR_NONE = Out("table", items=RUN_LINE.items, nullable=True)
#: One direct tell to the operator about a session: `key` names what it was about, `copy`
#: and `ring` say how its copy and its ring went, `why` says why one failed.
OPERATOR_TELL = _table(key=_texts(), copy=_text(), ring=_text(), why=_text(nullable=True))
#: A launched session's state: its relaunch, recycle, keep-warm and handoff prompt, its
#: direct tells to the operator, and whether it is red. When one launch's state could not
#: be read, its entry names the launch, says why in `unreadable`, holds null for its
#: relaunch, recycle, keep-warm and handoff prompt and no tells; the others stand.
SESSION_STATE = _table(
    session_id=_text(), request_id=_text(),
    relaunch=_table(state=_text(nullable=True), run=_RUN_LINE_OR_NONE,
                    made_by=_text(nullable=True), notices_refused=_texts(),
                    note_not_taken=Out("bool"), nullable=True),
    recycle=_table(on_expiry=_text(), at_limit=_text(), last=_RUN_LINE_OR_NONE,
                   told_at=_text(nullable=True), mark=_text(nullable=True), nullable=True),
    keep_warm=_table(on=Out("bool"), holds=_texts(), nudges=Out("int"),
                     last=_RUN_LINE_OR_NONE, window=_text(nullable=True), nullable=True),
    handoff_before_expiry=_table(on=Out("bool"), prompted_at=_text(nullable=True),
                                 nullable=True),
    red=Out("bool"), operators=Out("list", items=OPERATOR_TELL),
    since=_text(nullable=True), why=_text(nullable=True),
    word=_text(nullable=True), run_id=_text(nullable=True),
    unreadable=_text(nullable=True),
)
#: With `session`, `sessions` holds that session's state, or nothing and `refused` when no
#: launch holds the id; without, the state of every live launch.
STATE = {**STANDING, "sessions": Out("list", items=SESSION_STATE),
         "refused": Out("table", items=REFUSAL.items, nullable=True)}

#: One event of a run: `detail` is its detail as JSON text.
RUN_EVENT = _table(at=_text(), kind=_text(), detail=_text())
#: One run, cut to what the page shows: not the job that runs it, nor its pane.
RUN = _table(
    run_id=_text(), kind=_text(), mode=_text(), request_id=_text(), session_id=_text(),
    actor=_text(), state=_text(), outcome=_text(nullable=True), word=_text(nullable=True),
    detail=_text(nullable=True), repeats=Out("int"), created_at=_text(),
    updated_at=_text(), slot=_text(nullable=True), turn_number=Out("int", nullable=True),
    new_request_id=_text(nullable=True), repair_of=_text(nullable=True),
    handoff_path=_text(nullable=True, mark="path"),
    events=Out("list", items=RUN_EVENT),
)
RUNS = {**STANDING, "runs": Out("list", items=RUN)}

#: Where a running launch runs: its target, its slot, its project's key, and `folder`, the
#: last segment of its directory, a name and never a path.
WHERE = _table(target=_text(), slot=_text(nullable=True), project_key=_text(nullable=True),
               folder=_text())
#: A running launch's cache: `state` is `warm` or `cold`, `until` when a warm cache goes
#: cold, and `estimated` whether that time rests on a lifetime no request named.
CACHE = _table(nullable=True, state=_text(), until=_text(nullable=True),
               estimated=Out("bool"))
#: What a running launch waits on while its own turn is closed: `kind` is `subagents`,
#: else `agents` (agents it directs), else `holds` (its chain's open holds), and `count`
#: how many of them work or are open.
WAITS = _table(nullable=True, kind=_text(), count=Out("int"))
#: The latest message in a running launch's session: when, who said it (`you`, `agent`
#: or null) and its first line, which the gateway cuts.
ACTIVITY = _table(nullable=True, at=_text(), by=_text(nullable=True),
                  text=_text(nullable=True, mark="redact"))
#: One launch running now. `harness_name` is the name a person knows its harness by
#: (`moxi.harnesses.display_name`); `started_at` is when its row was written; `model` and `effort`
#: are the values it was launched with, null where it set none; `seat` is the name of the
#: seat preset it was made from, null for none. `round_step` is the round's step it was
#: made for as its row records it, `{round, stage, step}` (`stage` null for a round's own
#: step), null for a launch made for none; `warn_at` is its warning mark as its row records
#: it (`1x`, `1.5x`, `2x`, `30%`, `off`), null for none. `next_keep_alive_at` is
#: when keep-warm's next nudge is due, set only while `covered` is true: `cache.until`
#: less `keepwarm.OPEN_S` (900 s), a UTC time in whole seconds with `Z`, the moment its
#: window opens; a time already past means the next ask nudges. `cache`, `waits`,
#: `activity` and `next_keep_alive_at` are null and `covered` false while
#: nothing was read of them. `has_recorded_name` says whether the launch log records a
#: name for this launch. The comms name, when present, is in `identity`. `title` is
#: the title the user gave the session, null for none.
RUNNING_LAUNCH = _table(
    request_id=_text(), harness=_text(), harness_name=_text(), session_id=_text(nullable=True),
    name=_text(), has_recorded_name=Out("bool"), identity=_text(nullable=True),
    seat=_text(nullable=True), where=WHERE,
    started_at=_text(),
    model=_text(nullable=True), effort=_text(nullable=True), cache=CACHE,
    waits=WAITS, covered=Out("bool"), activity=ACTIVITY,
    next_keep_alive_at=_text(nullable=True),
    round_step=_table(nullable=True, round=_text(), stage=_text(nullable=True), step=_text()),
    warn_at=_text(nullable=True), title=_text(nullable=True),
)
#: A harness whose program is found here: its name and the name a person knows it by.
INSTALLED_HARNESS = _table(harness=_text(), harness_name=_text())
#: The launches running now, newest first: `count` of them, every one in `sessions`; and
#: `installed_harnesses`, each harness of the catalog whose program is found, in the
#: catalog's order, empty when the read failed.
RUNNING = {**STANDING, "count": Out("int"), "sessions": Out("list", items=RUNNING_LAUNCH),
           "installed_harnesses": Out("list", items=INSTALLED_HARNESS)}

#: usage's last room answer for one rotation entry, from `queue-room.json`.
QUEUE_ANSWER = _table(
    nullable=True, has_room=Out("bool"), wrap=Out("bool"), reason=_text(), why=_text(),
    window=_text(nullable=True), used_percent=Out("float", nullable=True),
    room_at=_text(nullable=True), room_expected=_text(nullable=True),
    at=_text(nullable=True),
)
#: One rotation entry, in rotation order, from `queue list`'s data.
QUEUE_ENTRY = _table(
    name=_text(), harness=_text(), in_rotation=Out("bool"),
    preset=_text(nullable=True), max_running=Out("int"), running=Out("int"),
    wall_clock_s=Out("int"), target=_text(),
    accepts=Out("list", items=Out("string"), nullable=True),
    has_rule=Out("bool"), pulled=Out("bool"), answer=QUEUE_ANSWER,
    refused=_texts(), warnings=_texts(), wrap_marks_note=_text(nullable=True),
)
#: One run-queue job. `harness` is `command` for a command job; `harness_name` is the name
#: a person knows it by (`moxi.harnesses.display_name`), the harness itself for a name no
#: harness has. `summary` is a command job's first three argv words, quoted for this
#: system, and null for an agent job. `group` is `running`, `waiting` or `ended`,
#: kept in `queue list`'s order. `notices` holds each terminal and hold notice's owner,
#: copies and resolution state. `count` is what `queue list` prints of a running job's
#: place in the command count (`counting.words`), null for an agent job, a job not running
#: and a job plainly in the count (`counting.IN_COUNT`); `watcher` is true for a job added
#: with `--watcher`.
QUEUE_JOB = _table(
    seq=Out("int"), job_id=_text(), group=_text(), state=_text(),
    reason=_text(nullable=True), work=_text(), harness=_text(), harness_name=_text(),
    harnesses=Out("list", items=Out("string"), nullable=True),
    summary=_text(nullable=True, mark="redact"),
    cwd=_text(mark="path"), entry=_text(nullable=True),
    position=Out("int", nullable=True), moved_first=Out("bool"),
    model=_text(nullable=True), run_harness=_text(nullable=True),
    since=_text(nullable=True), ends_by=_text(nullable=True),
    bound_s=Out("int", nullable=True), bound_from=_text(nullable=True),
    request_id=_text(nullable=True), session_id=_text(nullable=True),
    ended_by_hand=Out("bool"),
    created_at=_text(), updated_at=_text(), ended_at=_text(nullable=True),
    notices=Out("list", items=_table(kind=_text(), state=_text(), resolved=Out("bool"),
                                     owner=_table(name=_text(nullable=True),
                                                  state=_text(nullable=True)),
                                     copies=Out("list", items=_table(name=_text(),
                                                                     state=_text())))),
    count=_text(nullable=True, mark="redact"), watcher=Out("bool"),
)
#: The command count read from the queue's running command jobs
#: (`counting.Counts.as_json()`): the jobs in it of `commands_max`, those of them waiting,
#: the runs waiting outside it (`out`) of `run_waits_max`, those of them waiting to
#: rejoin, and the watchers counted apart of `watchers_max`. Null when the read failed.
QUEUE_COUNTS = _table(
    nullable=True, in_count=Out("int"), commands_max=Out("int"),
    counted_waiting=Out("int"), out=Out("int"), run_waits_max=Out("int"),
    wanting_in=Out("int"), watchers=Out("int"), watchers_max=Out("int"),
)
QUEUE = {**STANDING, "entries": Out("list", items=QUEUE_ENTRY),
         "presets_error": _text(nullable=True), "walked": Out("int"),
         "jobs": Out("list", items=QUEUE_JOB), "counts": QUEUE_COUNTS}

#: One setting of an opened queued job.
QUEUE_SETTING = _table(name=_text(), value=_text(mark="redact"))
#: One run of an opened queued job, with its bound and hand-off summary.
QUEUE_RUN = _table(
    n=Out("int", nullable=True), request_id=_text(nullable=True),
    session_id=_text(nullable=True), entry=_text(nullable=True),
    harness=_text(nullable=True), model=_text(nullable=True),
    target=_text(nullable=True), bound_s=Out("int", nullable=True),
    bound_from=_text(nullable=True), ends_by=_text(nullable=True),
    bound_words=_text(nullable=True), outcome=_text(nullable=True),
    end_reason=_text(nullable=True), exit_status=_text(nullable=True),
    ended_by_hand=Out("bool"),
    run_log=_text(nullable=True, mark="path"),
    handoff_path=_text(nullable=True, mark="path"),
    handoff_first_line=_text(nullable=True, mark="redact"),
    handoff_note=_text(nullable=True),
)
#: One event of an opened queued job.
QUEUE_EVENT = _table(id=Out("int"), at=_text(), kind=_text(),
                     line=_text(mark="redact"), detail=_text(mark="redact"))
#: One opened queued job: its settings, brief text, runs, hand-offs and events. This is the
#: one page answer that may carry a brief; launch list answers never carry one.
QUEUE_JOB_DETAIL = _table(
    nullable=True, seq=Out("int"), job_id=_text(), state=_text(),
    reason=_text(nullable=True), work=_text(), harness=_text(),
    harnesses=Out("list", items=Out("string"), nullable=True),
    chain=_text(), notify=_text(nullable=True), cwd=_text(mark="path"),
    actor=_text(), entry=_text(nullable=True),
    created_at=_text(), updated_at=_text(), ended_at=_text(nullable=True),
    position=Out("int", nullable=True), walked=Out("int"),
    moved_first=Out("bool"), first_rank=Out("int", nullable=True),
    wall_clock_note=_text(),
    argv=Out("list", items=Out("string", mark="redact"), nullable=True),
    settings=Out("list", items=QUEUE_SETTING),
    brief=_text(nullable=True, mark="redact"),
    runs=Out("list", items=QUEUE_RUN),
    events=Out("list", items=QUEUE_EVENT),
)
QUEUE_DETAIL = {**STANDING, "item": QUEUE_JOB_DETAIL,
                "refused": Out("table", items=REFUSAL.items, nullable=True)}
#: The answer of a queue job act (`hold`, `release`, `remove`).
QUEUE_ACTED = {"refused": Out("table", items=REFUSAL.items, nullable=True),
               "lines": _texts()}
#: The answer of `POST /api/queue-tick`.
QUEUE_TICKED = {"refused": Out("table", items=REFUSAL.items, nullable=True),
                "outcome": _text(), "enabled": Out("bool", nullable=True),
                "lines": _texts()}

#: One place the user launched in: a project's key, or null for a folder, with the folder
#: and the time of the newest launch there.
PLACE = _table(project_key=_text(nullable=True), cwd=_text(mark="path"), at=_text())
#: One projects row, as the place menu lists it: its key, kind and root.
LISTED = _table(key=_text(), kind=_text(), root=_text(mark="path"))
#: One of notes' inbox one-offs: its slug, its folder and when the folder last changed.
INBOX = _table(slug=_text(), path=_text(mark="path"), modified=_text())
#: `projects` is whether a launch here may name a project; `actor` is who the page
#: server launches as, whose launches the places are; `home` is the user's home folder
#: as the page server sees it. `listed` is every projects row, present only with
#: projects; `inbox` every inbox one-off, present only with notes; each is empty when its
#: module can't be read, and `unread` then says why (null when both were read).
PLACES = {**STANDING, "projects": Out("bool"), "actor": _text(), "home": _text(mark="path"),
          "places": Out("list", items=PLACE), "listed": Out("list", items=LISTED),
          "inbox": Out("list", items=INBOX), "unread": _text(nullable=True, mark="scrub")}

#: One slot a launch may name. `choosable` is whether a launch may name it now (a missing
#: one is made again at launch); `crashed` that the next launch's crash discovery reserves
#: it. `holder` and `until` (seconds since the epoch, null for a hold kept until released)
#: are a live hold's; `taken_by` is the launch that occupies the slot when the launch log
#: knows it; `parked` the session a park reservation keeps the slot for.
SLOT = _table(number=Out("int"), state=_text(), launchable=Out("bool"),
              choosable=Out("bool"), crashed=Out("bool"),
              holder=_text(nullable=True), until=Out("float", nullable=True),
              taken_by=_table(request_id=_text(), label=_text(), nullable=True),
              parked=_table(session_id=_text(), label=_text(), nullable=True))
#: Where a launch may run. `slots` is empty and `new_slot` false where slots can't be
#: used or read; `unread` is true only where slots is installed and can run and its
#: slots could not be read. `default` is the choice a launch starts with: `target` is
#: `slot` or `terminal`, and `slot` the one a launch naming none takes now, or null to
#: take a new one. `cloud_offered` is true where cloud is installed and loads, so a
#: session may be started in the cloud; `cloud_notes_offered` where it loads at the
#: interface that lets a start pick its notes.
TARGETS = {**STANDING, "slots": Out("list", items=SLOT), "new_slot": Out("bool"),
           "unread": Out("bool"),
           "default": _table(target=_text(), slot=Out("int", nullable=True)),
           "cloud_offered": Out("bool"), "cloud_notes_offered": Out("bool")}


#: The name a launch would take. `name` is the template rendered now, null while
#: `refused`; `template` is the text rendered and `from` whose it is, `project` or
#: `global`; `project` is the key of that project, null for `global`. `refused` is why a
#: template being edited can't be saved. `save` is what saving it writes, a launcher
#: setting's key and its value as the command line spells it; null while refused, and
#: when no template is being edited.
NAME = {**STANDING, "name": _text(nullable=True), "template": _text(), "from": _text(),
        "project": _text(nullable=True),
        "refused": Out("table", items=REFUSAL.items, nullable=True),
        "save": _table(nullable=True, key=_text(), value=_text())}


def _values_table() -> dict[str, Field]:
    """A launch request's `values`: every row a user may set, of the launcher and of each
    harness, by name, each optional. A list row, or one given more than once, takes a list
    of strings; any other row one string, spelled as the command line spells it."""
    out: dict[str, Field] = {}
    for rows in (catalog.launcher(), *(catalog.load(h) for h in catalog.HARNESSES)):
        for row in rows:
            if not row.settable:
                continue
            many = row.type == "list" or row.repeatable
            field = (Field("list", required=False, items=Field("string")) if many
                     else Field("string", required=False))
            if out.setdefault(row.name, field) != field:
                raise lb.PageError(f"the catalog row {row.name} is a list for one harness "
                                   "and a single value for another")
    return out


#: Every catalog key a launch request may set.
VALUES = _values_table()

#: A launch as the page asks for it: at most one preset, the value of each field the form
#: shows filled, the name of each it shows empty, whether a posture off its default is
#: meant, and the name of each field whose value was filled in from an earlier launch.
REQUEST = {
    "seat": Field("string", required=False, max=QUERY_MAX),
    "project_preset": Field("string", required=False, max=QUERY_MAX),
    "values": Field("table", required=False, items=VALUES),
    "leave_out": Field("list", required=False, max=len(VALUES),
                       items=Field("string", max=QUERY_MAX)),
    "off_posture": Field("bool", required=False),
    "filled": Field("list", required=False, max=len(VALUES),
                    items=Field("string", max=QUERY_MAX)),
    "form_version": Field("string", required=False, max=64),
    "resolution": Field("string", required=False, max=64),
}

#: The keys of a preset's table the page can send: every settable row, of the launcher
#: and of each harness, a seat's `home` and a preset's `listed` (`true` or `false`), each
#: spelled as a launch request's `values` spells it.
PRESET_VALUES = {**VALUES, "home": Field("string", required=False, max=PATH_MAX),
                 "listed": Field("string", required=False, max=QUERY_MAX)}
#: The most row names a preset save's lists take.
PRESET_ROWS_MAX = 256
_ROW_NAMES = Field("list", required=False, max=PRESET_ROWS_MAX,
                   items=Field("string", max=QUERY_MAX))


def _child_input_field(spec: children.KeySpec) -> Field:
    options = {"required": False}
    if spec.kind == "enum":
        options["values"] = spec.values
    if spec.kind == "list":
        options["items"] = Field("string")
    return Field(spec.kind, **options)


CHILD_REPORT_INPUT = {name: _child_input_field(spec)
                      for name, spec in children.REPORT_KEYS.items()}
CHILD_VALUES = {name: _child_input_field(spec) for name, spec in children.KEYS.items()}
CHILD_VALUES["report"] = Field("table", required=False, items=CHILD_REPORT_INPUT)
for _row_name, _field in PRESET_VALUES.items():
    CHILD_VALUES.setdefault(_row_name, _field)
CHILD_VALUE_TABLE = Field("table", required=False, items=CHILD_VALUES)

#: A preset as the page saves it. `values` holds the rows set, `cleared` names the rows
#: taken out; a row neither names is kept as the file has it. `was` is the table as the
#: page read it from `/api/presets`, each row spelled as there and a row sent with no
#: value or items (an inline brief) as "", with `was_rows` naming every row it held,
#: those `was` can't carry among them; with no `was` the preset is new. `old_name`
#: renames it; `start_from` (`seat.NAME` or `project.NAME`) starts a new one from
#: another preset's own rows.
PRESET_SAVE = {
    "kind": Field("enum", values=("seat", "project")),
    "name": Field("string", max=QUERY_MAX),
    "values": Field("table", required=False, items=PRESET_VALUES),
    "cleared": _ROW_NAMES,
    "was": Field("table", required=False, items=PRESET_VALUES),
    "was_rows": _ROW_NAMES,
    "old_name": Field("string", required=False, max=QUERY_MAX),
    "start_from": Field("string", required=False, max=QUERY_MAX),
    "children": Field("string", required=False),
    "detached_children": _ROW_NAMES,
    "was_children": Field("string", required=False),
}
#: A preset the page removes, with the table as it read it, as a save sends it.
PRESET_REMOVE = {key: PRESET_SAVE[key] for key in ("kind", "name", "was", "was_rows")}

#: What a launch would start. `refused` lists what stops it; `ticket` is issued only when
#: nothing does and the target is not `terminal`, whose `command` the page shows to copy.
#: `left_out` names the rows the launch leaves out that a layer set. `identity` is the
#: comms name the launch binds, null when it binds none, and `scope` the comms scope it
#: binds it in, null for the global scope; `identity_filled` is true when a project
#: preset's name sequence filled it (the ticket then signs the launch body with that same
#: `identity` in `values` and `"identity"` in `filled`).
#: `children` holds the resolved children after saved and typed activation and leave-outs,
#: in the shape the launch records. `removes` names the environment variables the launch takes out of the harness's
#: environment (a plain harness's `env_remove`), empty when it takes none.
CHILD_OVERRIDE = _table(name=_text(), value=_text())
PREVIEW_CHILD = _table(
    preset=_text(), origin=_text(), name=_text(), start=_text(), route=_text(),
    target=_texts(), lifetime=_text(), report_to=_text(),
    overrides=Out("list", items=CHILD_OVERRIDE),
)
PREVIEW = {
    "refused": Out("list", items=REFUSAL),
    "harness": _text(nullable=True), "mode": _text(nullable=True),
    "target": _text(nullable=True),
    "identity": _text(nullable=True), "scope": _text(nullable=True),
    "identity_filled": Out("bool"),
    "argv": Out("list", items=Out("string", mark="redact")),
    "stamps": Out("list", items=_table(name=_text(), value=_text())),
    "first_turn": _text(nullable=True, mark="redact"),
    "not_applied": _texts(), "warnings": _texts(), "left_out": _texts(),
    "removes": _texts(), "children": Out("list", items=PREVIEW_CHILD),
    "command": _text(nullable=True, mark="redact"),
    "request_id": _text(nullable=True), "ticket": _text(nullable=True),
    "expires_at": _text(nullable=True), "resolution": _text(nullable=True),
}

#: A refusal a page launch or resume meets before anything runs; null when it went ahead
#: (202 for a launch or resume), or for a terminal resume with the command to copy.
ACTED = {"refused": Out("table", items=REFUSAL.items, nullable=True)}
#: The answer of `POST /api/title`: the refusal, or null, and the title the launch keeps
#: now, null for none.
TITLED = {**ACTED, "title": _text(nullable=True)}
#: A page launch's refusal; for a launch in a terminal, which the page never runs, the
#: `moxi launcher run` command to copy too.
LAUNCHED = {**ACTED, "command": _text(nullable=True, mark="redact")}
#: A preset save's answer: `refused`, with `rows` naming the rows that differ when the
#: table changed on disk since the page read it; `changed`, whether the file changed;
#: `preset`, the preset as the file now holds it, spelled as `/api/presets` spells it
#: (null when refused); `problems`, the warnings it meets, or, when the check refused
#: it, every problem it meets.
PRESET_SAVED = {**ACTED, "rows": _texts(), "changed": Out("bool"),
                "preset": Out("table", items=PRESET.items, nullable=True),
                "problems": Out("list", items=PROBLEM)}
#: A preset removal's answer: `refused`, with `rows` as a save's.
PRESET_REMOVED = {**ACTED, "rows": _texts()}
CHILD_PRESET_SAVE = {
    "name": Field("string", max=QUERY_MAX), "values": CHILD_VALUE_TABLE,
    "cleared": _ROW_NAMES,
    "was": Field("table", required=False, items=CHILD_VALUES),
}
CHILD_PRESET_REMOVE = {"name": Field("string", max=QUERY_MAX),
                       "was": Field("table", required=False, items=CHILD_VALUES)}
CHILD_PRESET_SAVED = {key: value for key, value in PRESET_SAVED.items()
                      if key != "preset"}
CHILD_PRESET_SAVED["child"] = Out("table", items=CHILD_PRESET.items, nullable=True)
CHILD_PRESET_REMOVED = {**ACTED, "rows": _texts(),
                        "problems": Out("list", items=PROBLEM)}
CHILD_ATTACHMENT_SAVE = {
    "parent": Field("enum", values=("defaults", "seat", "project")),
    "preset": Field("string", required=False, max=QUERY_MAX),
    "name": Field("string", max=QUERY_MAX), "values": CHILD_VALUE_TABLE,
    "cleared": _ROW_NAMES,
    "was": Field("table", required=False, items=CHILD_VALUES),
    "detach": Field("bool", required=False),
}

#: The most notes names a cloud start takes.
NOTES_MAX = 64
#: The place a cloud start or its notes read names: a project's key or a folder (`scratch`
#: is refused, as is two places or none).
CLOUD_PLACE = {
    "project": Field("string", required=False, max=QUERY_MAX),
    "cwd": Field("string", required=False, max=PATH_MAX),
    "scratch": Field("bool", required=False),
}
#: A cloud start as the page asks for it: one place, the text in the box as the task, the
#: other projects' notes picked, in order, and `own_notes` false to leave the project's own
#: notes out.
CLOUD_START = {
    **CLOUD_PLACE,
    "task": Field("string", required=False),
    "notes": Field("list", required=False, max=NOTES_MAX,
                   items=Field("string", max=QUERY_MAX)),
    "own_notes": Field("bool", required=False),
}
#: One notes choice, as cloud gives it: its name and label, whether it is the place's own
#: project's, whether it may be picked, and why not when it may not.
NOTES_CHOICE = _table(name=_text(), label=_text(), own=Out("bool"), pickable=Out("bool"),
                      reason=_text())
#: The notes a cloud start may pick. `offered` is false, with no choices, where cloud does
#: not load at the interface that takes a pick. `available`, `reason`, `place_refused` and
#: `choices` are cloud's, in its order. `refused` is the launcher's refusal of the place,
#: or of a read that failed (`state` `failed`).
CLOUD_NOTES = {**STANDING, "offered": Out("bool"), "available": Out("bool"),
               "reason": _text(), "place_refused": _text(nullable=True),
               "choices": Out("list", items=NOTES_CHOICE),
               "refused": Out("table", items=REFUSAL.items, nullable=True)}
#: One line of a cloud start, as cloud gives it: the piece it is about, its state (`done`,
#: `skipped`, `not-checked` or `warning`) and its text.
CLOUD_LINE = _table(piece=_text(), state=_text(), text=_text(mark="redact"))
#: What a cloud start answers. `lines` are cloud's, in its order, on every answer, a
#: refused one included; `link` is the session's link to open, set only when it started;
#: `project` is the project cloud started it for. `refused` is the launcher's refusal
#: before cloud was asked, or cloud's own as `cloud-refused`, its line the problem.
CLOUD_STARTED = {**ACTED, "lines": Out("list", items=CLOUD_LINE),
                 "link": _text(nullable=True, mark="redact"),
                 "project": _text(nullable=True)}

#: How a start count read stands: `state` and `detail` as `STANDING`'s, `detail` saying
#: why with `why` set: `no-turns`, `old-turns`, `refused` (a start count's alone) or
#: `failed`; null when it stands up.
START_STANDING = {"state": _text(), "detail": _text(nullable=True, mark="scrub"),
                  "why": _text(nullable=True)}
#: One start text a switch can take away: its name on turns' start list, what the page
#: calls it, and why it has no switch (`always there`), null where it has one.
START_TEXT = _table(name=_text(), label=_text(), fixed=_text(nullable=True))
#: The start texts of turns' start plan, in order (none without turns at interface 18),
#: and `off`, the names `[defaults]` switches off.
START_TEXTS = {**START_STANDING, "names": Out("list", items=START_TEXT), "off": _texts()}
#: A start count the page asks for: the launch as `/api/preview` takes it, whether it
#: starts in a folder of its own that may not be there yet (its identity's name in the
#: agents folder), the names switched off (left out: the launch's own list), and the id
#: an earlier answer gave.
START_COUNT_ASK = {"launch": Field("table", items=REQUEST),
                   "own_folder": Field("bool", required=False),
                   "off": START_TEXT_NAMES,
                   "count": Field("string", required=False, max=QUERY_MAX)}
#: One row of a start count, in turns' order: `key`, unique in the count; the start
#: text's `name` and `label`; turns' `kind`, null where it gives none; `tokens`, null
#: where not known or locked; whether it is off, and locked (start-list text on a launch
#: no start text reaches); its words (`about`), and why it has no switch (`fixed`), null
#: where it has one.
START_ROW = _table(key=_text(), name=_text(), label=_text(), kind=_text(nullable=True),
                   tokens=Out("int", nullable=True), is_off=Out("bool"),
                   is_locked=Out("bool"), about=_text(mark="scrub"),
                   fixed=_text(nullable=True))
#: The instruction files of the person's own the tool reads: known or not, their tokens
#: in all and in each scope, whether that is a lower bound, and `reasons`, why nothing is
#: known, or what is missing, at most five and then how many more.
OWN_FILES = _table(nullable=True, is_known=Out("bool"), total_tokens=Out("int", nullable=True),
                   at_least=Out("bool"), every_project_tokens=Out("int", nullable=True),
                   this_folder_tokens=Out("int", nullable=True),
                   reasons=_texts(mark="scrub"))
#: A start count: the id that counts it again, the tool's name, whether it is counted in
#: the home folder for want of a place, whether start text reaches the launch, turns'
#: figures, its rows, the modules off for every agent by label, the person's own files,
#: how the count is made and what it leaves out. Without a count the figures are null
#: and the lists empty.
START_COUNT = {**START_STANDING, "count": _text(nullable=True),
               "harness_name": _text(nullable=True), "is_home": Out("bool"),
               "reached": Out("bool", nullable=True),
               "total_tokens": Out("int", nullable=True),
               "at_least": Out("bool", nullable=True),
               "used_tokens": Out("int", nullable=True),
               "room_tokens": Out("int", nullable=True),
               "rows": Out("list", items=START_ROW), "unlisted": _texts(),
               "own": OWN_FILES, "estimate": _text(), "not_counted": _text(nullable=True)}

#: Whose launches a read is about: a seat's, else a project's, else a folder's. The first
#: of the three that is given decides.
_WHOSE = {"seat": Field("string", required=False, max=QUERY_MAX),
          "project": Field("string", required=False, max=QUERY_MAX),
          "cwd": Field("string", required=False, max=PATH_MAX)}

_PAGED = {"limit": Field("int", required=False, max=LIMIT_MAX),
          "before": Field("string", required=False, max=QUERY_MAX)}


def _target(name: str) -> str:
    return f"moxi_launcher.pagehandlers:{name}"


PAGE = lb.Page(
    routes=(
        # keep-sorted start
        lb.Route("/api/accounts", "read", _target("read_accounts"),
                 query={"harness": Field("enum", required=False,
                                         values=catalog.HARNESSES)},
                 returns=ACCOUNTS),
        lb.Route("/api/agent-names", "read", _target("read_agent_names"),
                 query={"project": Field("string", required=False, max=QUERY_MAX),
                        "name": Field("string", required=False, max=QUERY_MAX)},
                 returns=AGENT_NAMES),
        lb.Route("/api/agents", "read", "moxi_launcher.agents_read:read_agents",
                 query={"limit": Field("int", required=False, max=AGENTS_MAX)},
                 returns=AGENTS),
        lb.Route("/api/agents-dir", "read", "moxi_launcher.new_agent:read_agents_dir",
                 returns=AGENTS_DIR),
        lb.Route("/api/catalog", "read", _target("read_catalog"), returns=CATALOG),
        lb.Route("/api/child-attachment", "act", _target("save_child_attachment"),
                 body=CHILD_ATTACHMENT_SAVE, returns=CHILD_PRESET_SAVED),
        lb.Route("/api/child-preset", "act", _target("save_child_preset"),
                 body=CHILD_PRESET_SAVE, returns=CHILD_PRESET_SAVED),
        lb.Route("/api/child-preset-remove", "act", _target("remove_child_preset"),
                 body=CHILD_PRESET_REMOVE, returns=CHILD_PRESET_REMOVED),
        lb.Route("/api/cloud-notes", "read", _target("read_cloud_notes"), query=CLOUD_PLACE,
                 returns=CLOUD_NOTES),
        lb.Route("/api/cloud-start", "act", _target("cloud_start"), body=CLOUD_START,
                 returns=CLOUD_STARTED),
        lb.Route("/api/ended", "read", _target("read_ended"),
                 query={"since": Field("string", max=QUERY_MAX)}, returns=ENDED),
        lb.Route("/api/events", "read", _target("events"), stream=True,
                 topics={"sessions": _table(**STANDING,
                                            sessions=Out("list", items=SESSION_STATE)),
                         "launches": _table(**STANDING,
                                            launches=Out("list", items=LAUNCH)),
                         "running": _table(**RUNNING),
                         "queue": _table(**QUEUE)}),
        lb.Route("/api/form", "read", _target("read_form"),
                 query={"seat": Field("string", required=False, max=QUERY_MAX),
                        "project_preset": Field("string", required=False, max=QUERY_MAX),
                        "harness": Field("enum", required=False,
                                         values=catalog.HARNESSES),
                        "identity": Field("string", required=False, max=QUERY_MAX)},
                 returns=FORM),
        lb.Route("/api/last", "read", _target("read_last"), query=_WHOSE, returns=LAST),
        lb.Route("/api/launch", "act", _target("launch"),
                 body={**REQUEST, "ticket": Field("string", max=1024)}, returns=LAUNCHED),
        lb.Route("/api/launches", "read", _target("read_launches"),
                 query={**_PAGED, "request": Field("string", required=False, max=QUERY_MAX)},
                 returns=LAUNCHES),
        lb.Route("/api/name", "read", _target("read_name"),
                 query={**{key: Field("string", required=False, max=QUERY_MAX)
                           for key in ("seat", "project", "model", "identity", "scope",
                                       "agent")},
                        "cwd": Field("string", required=False, max=PATH_MAX),
                        "harness": Field("enum", required=False, values=catalog.HARNESSES),
                        "template": Field("string", required=False, max=TEMPLATE_MAX),
                        "keep": Field("enum", required=False,
                                      values=(names.PROJECT, names.GLOBAL))},
                 returns=NAME),
        lb.Route("/api/new-agent", "act", "moxi_launcher.new_agent:save_new_agent",
                 body=NEW_AGENT, returns=NEW_AGENT_MADE),
        lb.Route("/api/places", "read", _target("read_places"), returns=PLACES),
        lb.Route("/api/preset", "act", _target("save_preset"), body=PRESET_SAVE,
                 returns=PRESET_SAVED),
        lb.Route("/api/preset-remove", "act", _target("remove_preset"), body=PRESET_REMOVE,
                 returns=PRESET_REMOVED),
        lb.Route("/api/presets", "read", _target("read_presets"), returns=PRESETS),
        lb.Route("/api/preview", "act", _target("preview"), body=REQUEST, returns=PREVIEW),
        lb.Route("/api/queue", "read", _target("read_queue"), returns=QUEUE),
        lb.Route("/api/queue-hold", "act", _target("hold_queue_job"),
                 body={"job_id": Field("string", max=QUERY_MAX),
                       "reason": Field("string", required=False, max=QUERY_MAX)},
                 returns=QUEUE_ACTED),
        lb.Route("/api/queue-job", "read", _target("read_queue_job"),
                 query={"job_id": Field("string", required=False, max=QUERY_MAX),
                        "seq": Field("int", required=False)},
                 returns=QUEUE_DETAIL),
        lb.Route("/api/queue-release", "act", _target("release_queue_job"),
                 body={"job_id": Field("string", max=QUERY_MAX)},
                 returns=QUEUE_ACTED),
        lb.Route("/api/queue-remove", "act", _target("remove_queue_job"),
                 body={"job_id": Field("string", max=QUERY_MAX)},
                 returns=QUEUE_ACTED),
        lb.Route("/api/queue-tick", "act", _target("tick_queue"),
                 body={}, returns=QUEUE_TICKED),
        lb.Route("/api/recent", "read", _target("read_recent"),
                 query={"request": Field("string", max=QUERY_MAX),
                        "target": Field("enum", values=catalog.launcher()["target"].values),
                        "slot": Field("string", required=False, max=QUERY_MAX)},
                 returns=RECENT),
        lb.Route("/api/recents", "read", _target("read_recents"), query=_WHOSE,
                 returns=RECENTS),
        lb.Route("/api/resume", "act", _target("resume"),
                 body={"session": Field("string", max=QUERY_MAX),
                       "slot": Field("string", required=False, max=QUERY_MAX),
                       "brief": Field("string", required=False),
                       "brief_file": Field("string", required=False, max=PATH_MAX),
                       "plain": Field("bool", required=False)},
                 returns={**ACTED, "command": _text(nullable=True)}),
        lb.Route("/api/run-sessions", "read", "moxi_launcher.run_sessions:read_run_sessions",
                 returns={**STANDING, "sessions": Out("list", items=_table(
                     run_unit=_text(), started_at=_text(), name=_text(),
                     harness=_text(), session_id=_text(nullable=True)))}),
        lb.Route("/api/running", "read", _target("read_running"), returns=RUNNING,
                 gateway=True),
        lb.Route("/api/runs", "read", _target("read_runs"),
                 query={**_PAGED, "run": Field("string", required=False, max=QUERY_MAX),
                        "request": Field("string", required=False, max=QUERY_MAX)},
                 returns=RUNS),
        lb.Route("/api/sessions", "read", _target("read_sessions"),
                 query={**_PAGED,
                        "actor": Field("string", required=False, max=QUERY_MAX),
                        "exclude": Field("string", required=False),
                        "recent": Field("bool", required=False),
                        "request": Field("string", required=False, max=QUERY_MAX),
                        "session": Field("string", required=False, max=QUERY_MAX),
                        "with_session": Field("bool", required=False)},
                 returns=SESSIONS),
        lb.Route("/api/start-count", "act", "moxi_launcher.start_count_page:count_start",
                 body=START_COUNT_ASK, returns=START_COUNT),
        lb.Route("/api/start-texts", "read",
                 "moxi_launcher.start_count_page:read_start_texts", returns=START_TEXTS),
        lb.Route("/api/state", "read", _target("read_state"),
                 query={"session": Field("string", required=False, max=QUERY_MAX)},
                 returns=STATE),
        lb.Route("/api/targets", "read", _target("read_targets"), returns=TARGETS),
        lb.Route("/api/title", "act", _target("set_title"),
                 body={"request": Field("string", max=QUERY_MAX),
                       "title": Field("string", max=names.TITLE_MAX_CHARS)},
                 returns=TITLED),
        # keep-sorted end
    ),
    assets="web",
)

__all__ = [
    # keep-sorted start
    "ACCOUNT",
    "ACCOUNTS",
    "ACTED",
    "ACTIVITY",
    "AGENT",
    "AGENTS",
    "AGENTS_DIR",
    "AGENT_NAME",
    "AGENT_NAMES",
    "CACHE",
    "CATALOG",
    "CLOUD_LINE",
    "CLOUD_NOTES",
    "CLOUD_PLACE",
    "CLOUD_START",
    "CLOUD_STARTED",
    "FIELD",
    "FORM",
    "FORM_ACCOUNT",
    "FORM_MODE",
    "FORM_ROW",
    "HANDED",
    "INBOX",
    "INSTALLED_HARNESS",
    "LAST",
    "LAUNCH",
    "LAUNCHED",
    "LAUNCHES",
    "LIMIT",
    "LIMIT_MAX",
    "LISTED",
    "NAME",
    "NEW_AGENT",
    "NEW_AGENT_MADE",
    "NOTES_CHOICE",
    "NOTES_MAX",
    "OWN_FILES",
    "PAGE",
    "PAST",
    "PATH_MAX",
    "PLACE",
    "PLACES",
    "PRESET",
    "PRESETS",
    "PRESET_REMOVE",
    "PRESET_REMOVED",
    "PRESET_ROWS_MAX",
    "PRESET_SAVE",
    "PRESET_SAVED",
    "PRESET_VALUES",
    "PREVIEW",
    "PROBLEM",
    "PROJECT_NAMES",
    "QUEUE",
    "QUEUE_JOB",
    "RECENT",
    "RECENTS",
    "RECENT_LAUNCH",
    "RECENT_REQUEST",
    "RECENT_SHOWS",
    "REFUSAL",
    "REQUEST",
    "RUN",
    "RUNNING",
    "RUNNING_LAUNCH",
    "RUNS",
    "RUN_EVENT",
    "RUN_LINE",
    "SEAT_NAME",
    "SESSIONS",
    "SESSION_STATE",
    "SLOT",
    "STANDING",
    "START_COUNT",
    "START_COUNT_ASK",
    "START_ROW",
    "START_STANDING",
    "START_TEXT",
    "START_TEXTS",
    "START_TEXTS_MAX",
    "START_TEXT_NAMES",
    "STATE",
    "TARGETS",
    "TEMPLATE_MAX",
    "TITLED",
    "VALUES",
    "WAITS",
    "WHERE",
    # keep-sorted end
]

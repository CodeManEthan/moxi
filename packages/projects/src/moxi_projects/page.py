"""projects' page: the routes its page server answers, declared as data.

    GET  /api/projects       every project, by key, with whether its root is a directory
                             now; only those of `kind` when it is given; this server's
                             home folder, and whether notes is installed
    GET  /api/project        one project, by `key` (matched ignoring case)
    GET  /api/github         the GitHub repo (`owner/name`) one project's root names, by
                             `key`, or null; the opened project asks it apart from the
                             list, so no read waits on git
    GET  /api/github-account the account `gh` is signed in to on github.com, or null,
                             and whether an installed package offers the public check
    GET  /api/github-name    whether that account has a repo named `name`
    POST /api/github-create  make the GitHub repo of project `key` and connect its
                             folder, with `gh repo create` (`moxi_projects.github_new`)
    GET  /api/folder         what is at `path` as typed (`~` taken as this server's
                             home): whether it is a directory, a git repository and
                             empty, the project it is in and how, and the key its last
                             segment would make, and whether that key is taken
    GET  /api/new-folder     what a new project's folder starts from: the projects folder
                             (the setting `projects_dir`, or none), this server's home
                             folder and the separator this system's paths use
    GET  /api/browse         the folders in `path`, or in Browse's first root, under the
                             roots Browse may list (the home folder and `browse.roots`),
                             folders alone and hidden ones left out, at most 200 by name
    GET  /api/kinds          the kinds a project may have, and every contribution or kind
                             that can't be used, with why
    GET  /api/questions      contribution questions for a project at `path`, with optional
                             `kind`, `create`, `key` and `lead`; `changed` (comma-separated
                             field names) asks for a set instead of an add
    GET  /api/where          the store file this server reads and writes, the git it
                             would run for a create (or none), and the line a write
                             would be refused with now (or none)
    GET  /api/packages       the packages that have a text at an agent's start, each
                             with its words and whether the agents of project `key`
                             are told about it, and whether this page may change that
    GET  /api/remove-check   what a remove of `key` would be refused with now, each
                             holder with its sentence, without removing
    GET  /api/remove-status  what the remove request `job` came to: removed, or refused
                             with each sentence
    POST /api/add            `moxi projects add KEY [--root DIR] [--create] [--kind KIND]
                             [--lead NAME] [--notes-root DIR]`
    POST /api/set            `moxi projects set KEY [--root DIR] [--kind KIND]
                             [--lead NAME | --no-lead] [--notes-root DIR | --no-notes-root]`
    POST /api/projects-dir   `moxi config set projects projects_dir PATH`, with `~`
                             taken as this server's home
    POST /api/agents-add     `moxi projects agents add KEY NAME`
    POST /api/agents-remove  `moxi projects agents remove KEY NAME`
    POST /api/packages-set   the packages the agents of project `key` aren't told
                             about, from a page opened from the operator's own terminal
    POST /api/remove         `moxi projects remove KEY`, keyed by the `job` the page
                             mints per press, answered at once with the outcome

**An act from the page does what the same verb does in the user's terminal, or refuses
before it makes anything.** Each handler calls the act the verb calls
(`moxi_projects.acts`), and each read the read API's function. Every act first asks ui's
check whether this server would write where the user's terminal does
(`moxi_projects.pagecheck`), and refuses while it would not or can't tell. The other
difference is the mint's bound: a create from the page gives `git init` and the first
commit 20 seconds together, not the verb's 30, so the answer, the failure message included, comes inside the shell's 30 second deadline for
it.

`POST /api/packages-set` is the one act no verb makes: it writes projects' setting
`packages.left_out_by_project`, which only the operator changes, so it also asks for the mark ui
gives a request from a page opened from the operator's own terminal, and refuses without
it (`moxi_projects.pagehandlers`).

Every root is marked `path`, and every refusal sentence, note and broken reason, which can
name a path, `redact`. Only the gateway acts on a mark, and no route here is the
gateway's.

The page's assets are what the repository's web build writes from `packages/projects/web/`
into this package's `web/`: `page.js`, the page, `home-projects.js`, Home's Projects
section, and `picker.js`, `card.js` and `add.js`, the components other pages may place.

The browser UI shell starts the page server on the first request for projects' page, and
loopback stops it when it has been idle. Only that server and loopback's export command
import this module, each in a process of its own: nothing in projects' announcement, read
API or CLI does. projects' distribution doesn't require ui, which comes with the `ui` extra,
so this module reaches loopback, ui's page-server base, only through
`moxi.modules.load("ui", ...)` and raises `ImportError` when that fails.
"""

from __future__ import annotations

from moxi import modules

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"projects' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: Where a remove request's outcome is read.
STATUS_ROUTE = "/api/remove-status"
#: The longest key, kind or agent name a request takes.
NAME_MAX = 256
#: The longest path a request takes.
PATH_MAX = 4096
#: The longest `job` a remove or a status read takes.
JOB_MAX = 64

_TEXT = lb.Out("string")
_MAYBE = lb.Out("string", nullable=True)
_PATH = lb.Out("string", mark="path")
_MAYBE_PATH = lb.Out("string", mark="path", nullable=True)
#: A sentence, which can name a path.
_SAYS = lb.Out("string", mark="redact")
_MAYBE_SAYS = lb.Out("string", mark="redact", nullable=True)
_NAMES = lb.Out("list", items=_TEXT)
_MAYBE_BOOL = lb.Out("bool", nullable=True)

_PROJECT_FIELDS = {
    "key": _TEXT,
    "root": _PATH,
    "kind": _TEXT,
    "lead": _MAYBE,
    "associated": _NAMES,
    "agents": _NAMES,
    "notes_root": _MAYBE_PATH,
    "created": _TEXT,
    "dirs": lb.Out("table", items=_PATH),
}
#: One project, as the read API's `Project` gives it: `agents` is the lead first, then
#: the associated set; `created` UTC, ISO 8601 with `Z`.
PROJECT = lb.Out("table", items=_PROJECT_FIELDS)
#: One project in the list: a `PROJECT` and `exists`, true when its root is a directory
#: now, false when nothing is there or it is not a directory, null when this server
#: can't say (the `stat` failed another way, or did not answer within the list's bound).
LISTED = lb.Out("table", items={**_PROJECT_FIELDS, "exists": _MAYBE_BOOL})

#: One kind: `module` is `projects` for a built-in one; `mint` is how a create makes its
#: root, `git`, `dir` or `refuse` (the page hides create for `refuse`).
KIND = lb.Out("table", items={"name": _TEXT, "doc": _TEXT, "module": _TEXT, "mint": _TEXT})
#: A contribution that won't load, or a kind that is blocked, and why.
BROKEN = lb.Out("table", items={"module": _TEXT, "reason": _SAYS})

#: The list: every project, `home`, this server's home folder (null when nothing places
#: one), under which a root is written `~/...`, and `notes_installed`, whether notes is
#: installed, without which no notes root is stored.
PROJECTS = {"projects": lb.Out("list", items=LISTED), "home": _MAYBE_PATH,
            "notes_installed": lb.Out("bool")}
ONE = {"project": PROJECT}
#: The GitHub repo the project's root names: `owner/name`, from the `origin` remote of
#: the root's own git repository, or null when it names none or git didn't answer within
#: the read's bound (`moxi_projects.pagestat.github`).
GITHUB = {"github": _MAYBE}
#: The account `gh` is signed in to on github.com, or null for no `gh`, not signed in or
#: no answer within `moxi_projects.github_new.READ_S`; `public_check`, whether an
#: installed package offers `mark_public`, the check for a public repo.
GITHUB_ACCOUNT = {"account": _MAYBE, "public_check": lb.Out("bool")}
#: Whether the account has a repo named `name`: `yes`, `no` or `unknown`.
GITHUB_NAME = {"name": _TEXT, "state": _TEXT}
#: A GitHub repo's making (`moxi_projects.github_new.create`): `state` one of `made`,
#: `refused`, `not_connected`, `timeout`, `connected_already`, `no_repo` and
#: `no_account`; `repo` the `ACCOUNT/NAME` asked for (the one the folder is connected to,
#: for `connected_already`), or null; `url` its address on GitHub, or null; `line` what
#: `gh` said it failed on, else empty; `command` the line that does by hand what was left
#: (tries again, or connects the folder), or null; `marked`: true when the public check
#: was switched on, false when it was asked for and isn't on, null when it wasn't asked
#: for or can't be known; `enable` the `moxi publishing enable` line, where `marked` is
#: false or the check was asked for on a repo that may be there, else null; `lines` what
#: the check said, shown as they are.
GITHUB_CREATED = {"state": _TEXT, "repo": _MAYBE, "url": _MAYBE, "line": _SAYS,
                  "command": _MAYBE_SAYS, "marked": _MAYBE_BOOL, "enable": _MAYBE_SAYS,
                  "lines": lb.Out("list", items=_SAYS)}
KINDS = {"found": lb.Out("list", items=KIND), "broken": lb.Out("list", items=BROKEN)}
#: What the Add panel says under its folder field, for the `path` typed. `path` is that
#: path with a leading `~` taken as this server's home, made normal; null, with every
#: other field, for a relative path, `~user`, or a `~` path while nothing places the
#: home. `exists`: whether it is a directory now; `has_git`: whether `<path>/.git` exists,
#: null when `exists` is false; each null when its `stat` did not answer within the
#: bound. `is_empty`: whether the directory holds nothing; null when the path is no
#: directory, or it couldn't be listed or didn't answer within the same bound.
#: `project`: the key of the project the path is in, or null; `how` the path
#: stands to it: `root` (its root), `inside` (under its root) or `worktree` (matched
#: through a linked git worktree's main tree). `key`: the path's last segment when it is a
#: valid key, else null; `taken`: whether a project already has that key, ignoring case.
#: `project`, `how` and `taken` are null when the store can't be read; `project` and
#: `how` are null too when the path's own `stat` did not answer.
AT_PATH = {"path": _MAYBE_PATH, "exists": _MAYBE_BOOL, "has_git": _MAYBE_BOOL,
          "is_empty": _MAYBE_BOOL, "project": _MAYBE, "how": _MAYBE, "key": _MAYBE,
          "taken": _MAYBE_BOOL}
#: What a form that makes a new project's folder starts from. `parent`: the projects folder
#: the setting `projects_dir` names, null when it isn't set or projects' config can't be
#: read; `home`: this server's home folder, null when nothing places one; `separator`:
#: the one this system's paths use, since the page may be open on another system.
NEW_DIR = {"parent": _MAYBE_PATH, "home": _MAYBE_PATH, "separator": _TEXT}
#: One folder Browse lists or passes through: its name, and its path as the system
#: writes it.
_DIR_ROW = lb.Out("table", items={"name": _SAYS, "path": _PATH})
#: Browse's answer (`moxi_projects.browse`). `roots`: each root with its `state`, `up`
#: (a directory now), `gone` (nothing there, or not a directory) or `unknown` (its `stat`
#: failed another way or didn't answer in time). `note`: why only the home is offered (the
#: config can't be read), or null. `path`: the folder listed, null when no root can be;
#: `root`, the root it is under; `crumbs`, from the root down to `path`, the root's name
#: the root itself. `folders`: at most `LIST_MAX` of its folders by name, and `more`, how
#: many more there are. `problem`: why `path` isn't listed (gone, can't be read, didn't
#: answer in time, or no root can be read), else null, with `folders` empty.
BROWSE = {"roots": lb.Out("list", items=lb.Out("table", items={"path": _PATH, "state": _TEXT})),
          "note": _MAYBE_SAYS, "path": _MAYBE_PATH, "root": _MAYBE_PATH,
          "crumbs": lb.Out("list", items=_DIR_ROW), "folders": lb.Out("list", items=_DIR_ROW),
          "more": lb.Out("int"), "problem": _MAYBE_SAYS}
#: What a remove of `key` would meet now, without removing: `key` as stored, and one row
#: per refusal. `module` is `projects` for the associated agents (its `sentence` names
#: them), else the contribution's module, with its sentence, which carries its own fix;
#: `fix` is set only for a contribution that won't load, raises or answers out of shape,
#: whose `sentence` is the reason. Empty when nothing would refuse it.
REMOVE_CHECK = {"key": _TEXT, "refusals": lb.Out("list", items=lb.Out("table", items={
    "module": _TEXT, "sentence": _SAYS, "fix": _MAYBE_SAYS}))}
#: One package that has a text at an agent's start: its name, the two lines of its
#: announcement (`short_summary` is empty where it sets none, and a page then shows
#: `summary`), and `ticked`, whether the project's agents are told about it.
PACKAGE = lb.Out("table", items={"name": _TEXT, "short_summary": _TEXT, "summary": _TEXT,
                                 "ticked": lb.Out("bool")})
#: The packages list (`moxi_projects.pagehandlers.packages`). `packages`: by name, every
#: one ticked when no `key` was sent; empty without turns. `changeable`: whether this
#: request carries the mark of a page opened from the operator's own terminal, so that
#: its `POST /api/packages-set` would be taken; `note` the words for why not, else null.
#: `left_out`: every name the list of project `key` holds, in the order kept, shown or
#: not, so that a page that writes the list can send back the names it doesn't show.
PACKAGES = {"packages": lb.Out("list", items=PACKAGE), "changeable": lb.Out("bool"),
            "note": _MAYBE_SAYS, "left_out": _NAMES}
#: The list as written: the project's key as stored, and the names its agents aren't
#: told about now.
LEFT_OUT = {"key": _TEXT, "left_out": _NAMES}
#: `store` is the store file; `git` the git a create would run, null when there is none
#: on this server's PATH; `note` the line an add, a set or a remove would be refused with
#: now, since this server would write elsewhere than the user's terminal or can't tell,
#: or null.
WHERE = {"store": _PATH, "git": _MAYBE_PATH, "note": _MAYBE_SAYS}
#: An add or a set: the project as it now stands, and notes that refuse nothing (a root
#: that doesn't exist yet, what a create made).
WRITTEN = {"project": PROJECT, "notes": lb.Out("list", items=_SAYS)}
#: An add or set: a write, `warnings`, what the write went ahead without (a contribution
#: skipped on add, a question or answer that failed, each with the fix), and `asked`, a line per
#: unanswered question, naming the command that sets
#: it later; each empty when there is none.
ADDED = {**WRITTEN, "warnings": lb.Out("list", items=_SAYS),
         "asked": lb.Out("list", items=_SAYS)}
#: One question, as `moxi_projects.api.Question` gives it: `choices` empty for
#: any text; `preset` an answer a module's setting settled, which projects acts on unasked;
#: `after` `[key, value]` when it is put only once that question of the module is answered
#: that value; `later` the command that sets it later.
QUESTION = lb.Out("table", items={
    "module": _TEXT, "key": _TEXT, "text": _SAYS, "choices": _NAMES, "suggested": _MAYBE,
    "preset": _MAYBE, "after": lb.Out("list", items=_TEXT, nullable=True), "later": _SAYS})
#: The questions an add or set of a project at `path` would put, in order; empty for a path this
#: server can't take (relative, `~user`, `~` with no home).
QUESTIONS = {"questions": lb.Out("list", items=QUESTION)}
#: A remove's outcome, as `/api/remove` and `/api/remove-status` answer it: `job` the
#: press it was kept under; `state` is `removed` or `refused`; `key` the project's key as
#: stored (as asked when there was none); `project` the key the request was kept under.
#: A refused one has its `reason`, `fix`, `sentences` (each contribution's, named by its
#: module, or the reason alone) and the `exit_code` the verb exits with; a removed one has
#: them null and empty. `warnings` holds what a remove that was made could not clear of
#: what is kept under the project's key, each with the command that clears it; only the
#: answer of the `/api/remove` that made the remove carries them, and every other is empty.
STATUS = {
    "job": _TEXT,
    "project": _TEXT,
    "created": _TEXT,
    "state": _TEXT,
    "key": _TEXT,
    "reason": _MAYBE_SAYS,
    "fix": _MAYBE_SAYS,
    "sentences": lb.Out("list", items=_SAYS),
    "exit_code": lb.Out("int", nullable=True),
    "warnings": lb.Out("list", items=_SAYS),
}

_KEY = lb.Field("string", max=NAME_MAX)
_NAME = lb.Field("string", max=NAME_MAX)
_MAYBE_NAME = lb.Field("string", required=False, max=NAME_MAX)
_MAYBE_DIR = lb.Field("string", required=False, max=PATH_MAX)
_FLAG = lb.Field("bool", required=False)

#: The most answers an add or set takes.
ANSWERS_MAX = 64
_ANSWERS = lb.Field("list", required=False, max=ANSWERS_MAX,
                    items=lb.Field("string", max=PATH_MAX))

#: The verb's fields. `answers` holds one `module.key=value` string per answer.
ADD_BODY = {"key": _KEY, "root": _MAYBE_DIR, "kind": _MAYBE_NAME, "lead": _MAYBE_NAME,
            "notes_root": _MAYBE_DIR, "create": _FLAG, "answers": _ANSWERS}
SET_BODY = {
    "answers": _ANSWERS,
    "key": _KEY,
    "kind": _MAYBE_NAME,
    "lead": _MAYBE_NAME,
    "no_lead": _FLAG,
    "no_notes_root": _FLAG,
    "notes_root": _MAYBE_DIR,
    "root": _MAYBE_DIR,
}
AGENT_BODY = {"key": _KEY, "name": _NAME}
#: The save of the projects folder: the folder, as typed.
PROJECTS_DIR_BODY = {"path": lb.Field("string", max=PATH_MAX)}
#: The most package names a project's list takes.
LEFT_OUT_MAX = 64
#: A project's key and `left_out`, every package its agents aren't told about from now
#: on: the whole list, which replaces the one kept, and empty for all told about.
LEFT_OUT_BODY = {"key": _KEY,
                 "left_out": lb.Field("list", max=LEFT_OUT_MAX,
                                      items=lb.Field("string", max=NAME_MAX))}
#: A GitHub repo for project `key`: `visibility`, and with `public`, `public_check`,
#: whether to switch on the check for a public repo (off when not sent).
GITHUB_CREATE_BODY = {"key": _KEY,
                      "visibility": lb.Field("enum", values=("private", "public")),
                      "public_check": _FLAG}
#: A remove: the project's key, and `job`, which the page mints for each press of its
#: remove button (32 hexadecimal characters; the handler refuses any other).
REMOVE_BODY = {"key": _KEY, "job": lb.Field("string", max=JOB_MAX)}


def _target(name: str) -> str:
    return f"moxi_projects.pagehandlers:{name}"


#: What the page server may hold before ui's doctor warns. Measured in a test shell on
#: Linux (Python 3.14), with the page opened, reloaded five times, then an edit, an
#: agent added and removed and an add, then left idle for 30 s: RSS 41-45 MB with 2, 20
#: or 200 projects, and 8 open fds idle, 12 to 14 just after the page's reads. The budget
#: is about twice the most that was seen.
BUDGET = {"rss": "90M", "fds": 32}

PAGE = lb.Page(
    assets="web",
    budget=BUDGET,
    routes=(
        lb.Route("/api/projects", "read", _target("projects"),
                 query={"kind": _MAYBE_NAME}, returns=PROJECTS),
        lb.Route("/api/project", "read", _target("project"), query={"key": _KEY},
                 returns=ONE),
        lb.Route("/api/github", "read", _target("github"), query={"key": _KEY},
                 returns=GITHUB),
        lb.Route("/api/github-account", "read", _target("github_account"),
                 returns=GITHUB_ACCOUNT),
        lb.Route("/api/github-create", "act", _target("github_create"),
                 body=GITHUB_CREATE_BODY, returns=GITHUB_CREATED),
        lb.Route("/api/github-name", "read", _target("github_name"),
                 query={"name": _KEY}, returns=GITHUB_NAME),
        lb.Route("/api/folder", "read", _target("at_path"),
                 query={"path": lb.Field("string", max=PATH_MAX)}, returns=AT_PATH),
        lb.Route("/api/browse", "read", _target("browse"),
                 query={"path": lb.Field("string", required=False, max=PATH_MAX)},
                 returns=BROWSE),
        lb.Route("/api/kinds", "read", _target("kinds"), returns=KINDS),
        lb.Route("/api/new-folder", "read", _target("new_dir"), returns=NEW_DIR),
        lb.Route("/api/questions", "read", _target("questions"),
                 query={
                     "changed": _MAYBE_NAME,
                     "create": _FLAG,
                     "key": _MAYBE_NAME,
                     "kind": _MAYBE_NAME,
                     "lead": _MAYBE_NAME,
                     "path": lb.Field("string", max=PATH_MAX),
                 },
                 returns=QUESTIONS),
        lb.Route("/api/where", "read", _target("where"), returns=WHERE),
        lb.Route("/api/packages", "read", _target("packages"),
                 query={"key": _MAYBE_NAME}, returns=PACKAGES),
        lb.Route("/api/remove-check", "read", _target("remove_check"), query={"key": _KEY},
                 returns=REMOVE_CHECK),
        lb.Route(STATUS_ROUTE, "read", _target("remove_status"),
                 query={"job": lb.Field("string", max=JOB_MAX)}, returns=STATUS),
        lb.Route("/api/add", "act", _target("add"), body=ADD_BODY, returns=ADDED),
        lb.Route("/api/set", "act", _target("set_fields"), body=SET_BODY, returns=ADDED),
        lb.Route("/api/projects-dir", "act", _target("save_projects_dir"),
                 body=PROJECTS_DIR_BODY, returns=NEW_DIR),
        lb.Route("/api/agents-add", "act", _target("agents_add"), body=AGENT_BODY,
                 returns=ONE),
        lb.Route("/api/agents-remove", "act", _target("agents_remove"), body=AGENT_BODY,
                 returns=ONE),
        lb.Route("/api/packages-set", "act", _target("set_left_out"), body=LEFT_OUT_BODY,
                 returns=LEFT_OUT),
        lb.Route("/api/remove", "act", _target("remove"), body=REMOVE_BODY,
                 returns=STATUS),
    ),
)

__all__ = ["ADD_BODY", "ADDED", "AGENT_BODY", "ANSWERS_MAX", "AT_PATH", "BROKEN", "BROWSE", "BUDGET",
           "GITHUB", "GITHUB_ACCOUNT", "GITHUB_CREATED", "GITHUB_CREATE_BODY", "GITHUB_NAME",
           "KIND", "KINDS", "LEFT_OUT", "LEFT_OUT_BODY", "LEFT_OUT_MAX", "LISTED",
           "NEW_DIR", "ONE", "PACKAGE", "PACKAGES", "PAGE", "PROJECT", "PROJECTS",
           "PROJECTS_DIR_BODY", "QUESTION",
           "QUESTIONS", "REMOVE_BODY", "REMOVE_CHECK",
           "SET_BODY", "STATUS", "STATUS_ROUTE", "WHERE", "WRITTEN"]

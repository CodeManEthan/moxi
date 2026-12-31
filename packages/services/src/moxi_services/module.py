"""The announcement of Moxi's services module, which moxi.modules reads.

services keeps one list of every daemon and timer on the machine: the ones modules
declare, commands the user adds, and units already on the system the user adopts. A
command the user adds becomes a unit through the core's writer, from services' run-time
declarations (`UNITS_FROM`). Its one timer of its own, `alerts`, behind
`alerts.enabled`, runs a pass every 15 minutes that tells the queue owner, through comms,
when a doctor row or a timer's run starts failing, reminds daily and says when it clears.
Its approval watch, `approvals`, a run-time declaration with no switch, runs every 15
minutes while something is approved or owed to the operator: it turns a changed approved
timer off and tells the operator. With the `ui` extra, it has a page in the browser UI shell and a block on the shell's
home.
"""

#: Interface 1 of `moxi_services.api`: `service(name)`, one of the user's services by name.
INTERFACES = frozenset({1})
API = "moxi_services.api"
#: What `moxi services` runs, in process, as `main(argv, prog="moxi services")`.
CLI = "moxi_services.cli:main"
SUMMARY = "Moxi's services: one list of every daemon and timer on the machine, with start, stop, enable, disable, add, remove and watch."
SHORT_SUMMARY = "every daemon and timer on the machine"
OPTIONAL = {
    "comms": "The alert pass tells the queue owner when a doctor row or a timer's run "
             "starts failing, reminds daily and says when it clears, under services' "
             "reserved name; without comms it keeps its record and prints what it "
             "would tell. A message read through comms' interface 8 can approve a timer "
             "or daemon to turn on (`enable --approved comms:<id>`), and a refusal names "
             "the connector's chat when comms reads it as linked; without comms the "
             "operator approves at their own terminal.",
    "launcher": "A plain yes approves a timer or daemon: an agent's refused turn-on also "
                "asks the operator through the launcher's door (interface 12), a yes there "
                "or one typed to the agent and quoted counts, and `enable --request RID` "
                "reads it; without the launcher only the request's code and the terminal "
                "approve.",
    "projects": "Project keys on services, and projects' remove check: a project is not "
                "removed while a service still names it.",
    "secrets": "Redacts the text of logs read at the desk with the credentials and broad sets.",
    "slots": "What a stop or restart of slots' server would end: the services page "
             "and `moxi services stop` and `restart` read the sessions, open slots and "
             "jobs in its slots, warn with the count, and refuse the act while more runs "
             "there than was shown; the command asks at the operator's own terminal and "
             "refuses any other run without --force.",
    "turns": "The schedule guard: an agent's shell command that would turn on a timer, "
             "a scheduled job or a login service is refused and sent to moxi services, "
             "which asks the operator's approval, while schedule_guard.enabled is on; "
             "while prompt_approval.enabled is on, a prompt typed to the asking Claude "
             "session that says approve and the request's code approves it; without "
             "turns nothing refuses such a command, and only the terminal and comms "
             "approve. The background-shell guard tells a Claude Code session to "
             "register a program that should keep running after the session ends.",
    "ui": "The services page in the browser UI shell: every row with its verdict, start, "
          "stop, restart, run, enable, disable, add and remove, and a count of the rows "
          "by verdict on the shell's home.",
}
GATED = {}
INTERNAL_ENV = {}
#: The send-only name the alert pass tells under, through comms' teller.
RESERVED_NAMES = ["services"]
#: The timer the core writes once its switch is on: one alert pass.
TIMERS = {"alerts": {"command": "moxi-services-alerts", "args": [], "every": "15m",
                     "switch": "alerts.enabled",
                     "doc": "tell the queue owner when a doctor row or a timer's run "
                            "starts failing",
                     "title": "Services alerts",
                     "purpose": "Tells the queue owner when a check or a timer's run "
                                "starts failing, reminds daily and says when it clears."}}
#: The config schema: the alert pass's switch, and one on/off switch per adopted Linux
#: timer, by its row's name.
SETTINGS = "settings.toml"
#: Run again by `moxi install services`, the upgrade path: it migrates an existing
#: store and makes none.
SETUP = "moxi_services.lifecycle:setup"
#: Run before `moxi uninstall services` removes anything: it refuses while a service the
#: user added still has its unit here, and gives every adopted Linux timer back as it was.
TEARDOWN = "moxi_services.lifecycle:teardown"
SEGMENT = None
#: The announcement schema services speaks: 6 adds its timers' words for a person
#: (`title` and `purpose` in `TIMERS` and in the approval watch's run-time declaration).
ANNOUNCES = 6
#: The user's written rows, and the approval watch while it is needed, as run-time
#: declarations the core's writer makes units from.
UNITS_FROM = "moxi_services.units:declared"
#: The registry of the user's rows. The first add makes it, so the core's doctor reads
#: it as fine while it is missing. It holds what the user typed, so nothing can rebuild
#: it. The gate's run lines and logs in services' state directory are the core's stores.
#: The alert pass's record of each failing row's episode, its alerts and their readers:
#: a lost one only starts the counts again.
STORES = {
    "alerts": {"root": "state", "path": "alerts.json", "kind": "file", "private": True,
               "retention": "keep", "rebuildable": True, "lazy": True},
    "background-shell-marks": {"root": "state", "path": "background-shell-marks",
                               "kind": "dir", "private": True, "retention": "keep",
                               "rebuildable": True, "lazy": True},
    "registry": {"root": "data", "path": "services.db", "kind": "sqlite",
                 "private": True, "retention": "keep", "rebuildable": False,
                 "lazy": True},
}
#: services' own checks: its store, each user row's verdict, the project keys and the
#: alert pass.
DOCTOR = "moxi_services.doctor:rows"
#: services' page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_services.page:PAGE"
#: The page; the block the shell's home places: how many rows are ok, warn, fail and
#: off, linking to the page; and the facts the Projects page places, which report each
#: project's failed services and warnings and the opened project's `Services` row.
#: The page's `phone_needs` says it is a page for a paired phone, and lists the other
#: modules its phone screen is made of: none, since that screen reads and acts through
#: services' own routes alone.
COMPONENTS = {
    "page": {"script": "page.js", "title": "Services", "contract": 1, "place": "page",
             "group": "setup", "order": 30, "phone_needs": [],
             "doc": "Every daemon and timer on the machine, grouped by project, with "
                    "its verdict, the acts on it, and add"},
    "summary": {"script": "summary.js", "title": "Services", "contract": 1,
                "place": "block", "home": True,
                "doc": "How many rows are ok, warn, fail and off, linking to the page"},
    "project-facts": {"script": "project-facts.js", "title": "Services",
                      "doc": "Each project's failed services and warnings, for the Projects "
                             "page",
                      "contract": 1, "place": "inline",
                      "attributes": {"projects": {"type": "string",
                                                  "doc": "the projects the page holds, JSON"},
                                     "open": {"type": "string",
                                              "doc": "the key of the opened project"}}},
}

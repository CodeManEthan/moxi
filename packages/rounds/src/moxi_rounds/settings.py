"""rounds' config, read through `moxi.config` at each use.

The schema is `settings.toml` beside this file. `load()` gives the settings as they
stand. Every key is read at its use, so an edit takes effect at the next command.

`check_text(text)` is the module's whole loader over a config text, the announcement's
`CONFIG_CHECK`. It reads the text against the schema, then holds it to rounds' own rules
(`check`): `flows`, `models` and `projects` are tables the schema gives no item type, so
what a flow and a project table may hold is checked here. Where the core requires memory
caps (`memory_cap.required`), `check_text` alone also refuses a project's check or
`ci.local` table with no `memory_mib`; `load` does not, so every other command reads the
file as it stands.

A setting is read for a round or for a build. `round_setting` reads one of `ROUND_KEYS`
for the round's home project; `build_setting` reads one of `BUILD_KEYS` for the build's
repo. Each takes the project's own table first, then `defaults`, except `brief`, whose
`defaults` lines come first and the project's own after them: a project's brief adds
to the lines every build carries, it doesn't replace them. `role_brief` adds the same
way, role by role: a table of `BRIEF_ROLES`, each a list of lines for the briefs
`moxi rounds brief` writes for that role.
A round opened with no flow named reads `new_round_flow`: the project's own `flow`, else
`track` for a project in `tracked_projects` (`is_tracked`), else `defaults.flow`. `track`
and `untrack` put a project's key in that list and take it out, the one write of rounds'
config file here.
`project_setting` reads one of `PROJECT_KEYS`, which only a project's own table holds:
its checklist, its watched paths and its verifier's brief lines.
`render_settings` reads the render table of a build's repo: each key of `defaults.render`
from the project's `[projects.<key>.render]` first, key by key, and its `brief`,
`command` (the argv that takes a build's screenshots), and `memory_mib` and `workers`
(what one run of it declares to the check line, as a check's table does), which only a
project's render table holds. `moxi config rounds check` warns of each project whose judge is on and that
sets no command (`render_notes`). A render page is named `<module>` or
`<module>:<route>` (`page_problem`).
The `sweep`, `check_lock` and `watched_paths_guard` keys are this machine's and belong to
no project, so they are read as they stand (`settings["sweep.armed"]`).

**Lanes.** A lane is a machine of the machines record (`moxi machines`), named by the
machine's name: the record says how to reach it, how Moxi runs there and how long reaching
it may take, and rounds keeps none of that. `[lanes.<name>]`, this machine's and
optional, holds only the lock file that machine's own scheduled work holds
(`shared_lock`), which the far side takes for each run. A `[lanes.<name>]` that still
holds a machine's detail (`MOVED_LANE_KEYS`, which never shipped in a release) is refused
with the commands that move it into the record (`move_fix`). `lane` gives a lane as rounds
uses it, its machine read from the record at each call, or None when the lane can't be
used, and `lane_absent` says why and what fixes it: machines isn't installed, the record
lacks the machine, its `reach` is `none`, or the record can't be read. rounds reads no
role of a machine: a project lane runs on any machine reached by ssh.

A project sends checks only to the lanes its own `[projects.<key>.lanes.<name>]` tables
name, in the order it names them (`project_lanes`), each needing no `[lanes.<name>]`: each
may give the words the check runs there (`command`, `scoped`), its time limit,
`memory_mib` and `workers` there, the `preflight` lines run there before each run, and
which builds stay off it by what they pick: more than `packages_max` packages (0 is no
limit), or one of `not_packages`. A project's `check_places` names the places its whole
check may run, in order: `PLACE_HERE`, its lanes' names, and `PLACE_CLOUD` where
`check_by` is "cloud" and rounds starts the sessions itself (`cloud_check.start`).
`check_text` prints, after its check, a note for each lane table that gives its own
words, with the project's words beside them (`lane_notes`): the two copies can drift; and
a note for each project lane whose machine can't be used, or one when machines isn't
installed (`machine_notes`): the record is another module's, so what it lacks is never a
refusal here; and a warning for each project that still sets the legacy `drift_ignore`
(`bookkeeping.legacy_notes`), which is read, never refused. It prints them for `moxi
config` (check, set and unset), not for the doctor, which runs the same check for its
settings row and gives rows, not notes (`_under_doctor`).

**Levels and kinds.** `[levels]` and `[kinds]` are the urgency levels a build stands at
and the kinds of build that give them, each a table of named tables; a table set in the
file replaces the whole shipped default. `check` holds them to the rules every reader
leans on (`_check_levels`, `_check_kinds`): the order reads alone, then batched, then
never; exactly one level is plain, batched and not asking; exactly one runs never; a
kind names configured levels and a rank from `RANK_MIN` to `RANK_MAX`; `start_kind`, in
`defaults` and in each project's table, names a configured kind (`_check_start_kind`),
except the shipped value where nobody set it, which a `[kinds]` table without it leaves
to the self-start to pass over. What each level
declares is read through `levels`. Under `moxi config rounds check` alone
(`_under_file_check`), `check_text` also names each open build whose recorded level is
gone or now declares other values (`levels.changed_notes`); that is never a refusal.

A project's table is `[projects.<key>]`, and its name finds the project the way the
projects list finds one: ignoring case. So `project_table` gives the same table for
`proj-a` however the table's name or the key is written, and two tables whose names
differ only in case are refused, since both would be the one project's.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping

from moxi.config import DEFAULT, FILE, ConfigError, Schema

from . import flows, paths
from .paths import MODULE

SCHEMA_RESOURCE = "settings.toml"
#: The public key of a pick's relative package path template.
PICK_DIR_KEY = "folder"

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def load(*, path=None):
    """rounds' settings as they stand, read from `path` when given, else from rounds'
    own config file. Raises `moxi.config.ConfigError`, or `UnfencedTest` under a test
    whose rounds config directory no Moxi variable places: the core reads its own file
    through a layout of its own, so rounds' config directory is resolved first, through
    `paths`."""
    from moxi import config

    if path is None:
        paths.config_dir()
    return check(config.load(MODULE, schema(), path=path))


def launcher_queue_enabled() -> bool | None:
    """The launcher's queue switch, or None when its schema is missing."""
    from moxi import config, modules

    found = modules.announced("launcher")
    schema = config.schema_for(found) if found.ok else None
    if schema is None:
        return None
    paths.launcher_config_dir()
    return config.load("launcher", schema)["queue.enabled"]


def check_text(text: str) -> None:
    """The module's whole loader over config text `text`. Raises
    `moxi.config.ConfigError` when it refuses."""
    import sys

    from moxi import config

    checked = check(config.check_text(MODULE, schema(), text))
    _check_required_memory(checked)
    if _under_doctor():
        return
    from . import bookkeeping

    for line in (*lane_notes(checked), *machine_notes(checked),
                 *bookkeeping.legacy_notes(checked), *render_notes(checked)):
        print(line, file=sys.stderr)
    if _under_file_check():
        from . import levels

        for line in levels.changed_notes(checked):
            print(line, file=sys.stderr)


def _under_file_check() -> bool:
    """Whether this call came through the core's check of the config file as it is
    (`moxi.config._check_config`, which `moxi config <module> check` runs), not through
    `moxi config set` or `unset`, which check a draft. The doctor runs the same check,
    and `check_text` returns before this under it."""
    import inspect

    frame = inspect.currentframe()
    while frame is not None:
        if (frame.f_globals.get("__name__") == "moxi.config"
                and frame.f_code.co_name == "_check_config"):
            return True
        frame = frame.f_back
    return False


def _under_doctor() -> bool:
    """Whether this call came from the core's doctor (`moxi.doctor`), which runs a
    module's `CONFIG_CHECK` for its settings row."""
    import inspect

    frame = inspect.currentframe()
    while frame is not None:
        name = str(frame.f_globals.get("__name__", ""))
        if name == "moxi.doctor" or name.startswith("moxi.doctor."):
            return True
        frame = frame.f_back
    return False


def check(settings):
    """`settings` as read against the schema, held to rounds' own rules and returned as
    given. `load` and `check_text` both pass what they read through here. Raises
    `moxi.config.ConfigError` naming the key and the fix."""
    flows.check(settings)
    _check_sitting_at(settings.file, "defaults.sitting_at",
                      settings["defaults.sitting_at"])
    for cap in STAGE_CAPS:
        _check_stage_cap(settings.file, f"defaults.{cap}", settings[f"defaults.{cap}"])
    for key, least in SMALL_FIXES_COUNTS.items():
        _check_small_fixes_count(settings.file, f"defaults.{key}",
                                 settings[f"defaults.{key}"], least)
    _check_small_fixes_range(settings, "defaults", {})
    _check_disposable(settings.file, "defaults.disposable",
                      settings["defaults.disposable"])
    _check_grace(settings.file, "sweep.grace_hours", settings["sweep.grace_hours"])
    for key, least in DRIVE_COUNTS.items():
        _check_small_fixes_count(settings.file, key, settings[key], least)
    for key in ("go.look_minutes", "go.tries"):
        _check_small_fixes_count(settings.file, key, settings[key], 1)
    for key, least in HELD_COUNTS.items():
        _check_small_fixes_count(settings.file, key, settings[key], least)
    _check_at_once(settings.file, "check_lock.at_once", settings["check_lock.at_once"])
    _check_batches_at_once(settings.file, "defaults.batches_at_once",
                           settings["defaults.batches_at_once"])
    _check_levels(settings.file, "levels", settings["levels"])
    _check_kinds(settings.file, "kinds", settings["kinds"], settings["levels"])
    _check_start_kind(settings, "defaults", None)
    _check_server_error_minutes(settings.file, "defaults.ci_server_error_minutes",
                                settings["defaults.ci_server_error_minutes"])
    _check_let_finish_minutes(settings.file, "defaults.let_finish_minutes",
                              settings["defaults.let_finish_minutes"])
    _check_stall_minutes(settings.file, "defaults.stall_notice_minutes",
                         settings["defaults.stall_notice_minutes"])
    _check_ready_days(settings.file, "defaults.ready_notice_days",
                      settings["defaults.ready_notice_days"])
    _check_small_fixes_count(settings.file, "defaults.later_again_days",
                             settings["defaults.later_again_days"], 0)
    _check_need(settings.file, "check_lock.need_mib", settings["check_lock.need_mib"])
    _check_peaks(settings)
    _check_workers_max(settings.file, "check_lock.workers_max",
                       settings["check_lock.workers_max"])
    _check_disk_need(settings.file, "check_lock.disk_need_mib",
                     settings["check_lock.disk_need_mib"])
    _check_start_spacing(settings.file, "check_lock.start_spacing_s",
                         settings["check_lock.start_spacing_s"])
    _check_load_wait(settings.file, "check_lock.load_wait_max_s",
                     settings["check_lock.load_wait_max_s"])
    _check_start_free(settings.file, "check_lock.start_free_mib",
                      settings["check_lock.start_free_mib"])
    _check_hold_spacing(settings.file, "check_lock.hold_spacing_max_s",
                        settings["check_lock.hold_spacing_max_s"])
    _check_between_checks(settings.file, "check_lock.between_checks_s",
                          settings["check_lock.between_checks_s"])
    _check_pass_max(settings.file, "check_lock.pass_max_s", settings["check_lock.pass_max_s"])
    _check_stall_notice(settings.file, "check_lock.stall_notice_minutes",
                        settings["check_lock.stall_notice_minutes"])
    _check_director(settings.file, "defaults.director", settings["defaults.director"])
    _check_landed_to(settings.file, "defaults.landed_to", settings["defaults.landed_to"])
    for key in RENDER_KEYS:
        _RENDER_CHECKS[key](settings.file, f"defaults.{RENDER_KEY}.{key}",
                            settings[f"defaults.{RENDER_KEY}.{key}"])
    _check_role_brief(settings.file, "defaults.role_brief", settings["defaults.role_brief"])
    _check_lanes(settings.file, settings["lanes"])
    named: dict[str, str] = {}
    for name, table in settings["projects"].items():
        first = named.setdefault(name.casefold(), name)
        if first != name:
            raise ConfigError(
                settings.file, f"projects.{name}",
                f"names the project that [projects.{first}] names: a project's key is "
                "matched ignoring case, so the two tables are one project's",
                f"keep the project's settings in one table, [projects.{first}]")
        _check_project(settings.file, name, table)
        _check_small_fixes_range(settings, f"projects.{name}", table)
        _check_start_kind(settings, f"projects.{name}", table)
        if isinstance(table, dict) and LANES_KEY in table:
            _check_project_lanes(settings.file, f"projects.{name}.{LANES_KEY}",
                                 table[LANES_KEY])
    _check_rounds_dirs_apart(settings)
    return settings


# --- a setting, for a round or for a build ----------------------------------------------

#: The keys read for a round, from its home project.
ROUND_KEYS = ("flow", "dir", "ratify", "trace", "exists_check", "idle_days", "dormant_days",
              "slice_minutes", "sitting_at", "stall_notice_minutes",
              "hurry_words",
              "ready_notice_days",
              "drive",
              "drive_fix_passes",
              "drive_load_line",
              "drive_rounds",
              "land_command",
              "later_again_days",
              "small_fixes",
              "small_fixes_days",
              "small_fixes_files",
              "small_fixes_least",
              "small_fixes_most",
              "stage_files",
              "stage_packages",
              "start_kind",
              "start_when_ready",
              "widening_words")
#: The round keys that cap one stage of a design: the files it declares, and its
#: packages. 0 is no cap.
STAGE_CAPS = (
    "stage_files",
    "stage_packages",
)
#: The small fixes' numbers, each with the least it takes: the most files and fixes a
#: group holds and the least it is made with, from 1, and the days its oldest waits
#: before a group is made with fewer, from 0.
SMALL_FIXES_COUNTS = {"small_fixes_files": 1, "small_fixes_most": 1,
                      "small_fixes_least": 1, "small_fixes_days": 0}
#: The driver's counts and the least each may be.
DRIVE_COUNTS = {"defaults.drive_fix_passes": 0,
                "drive.per_tick": 1,
                "drive.sweep_minutes": 0}
#: The counts that let a chat app's questions go, and the least each may be.
HELD_COUNTS = {"asking.held_max": 0,
               "notices.chat_quiet_minutes": 0}
#: The keys read for a build, from the build's repo.
BUILD_KEYS = ("into", "land", "check", "check_by", "check_places", "cloud_build", "cloud_check", "ci", "finish", "check_on",
              "shared_paths",
              "drift_ignore", "drift_merge", "keep_branch", "lock_ref", "brief", "disposable",
              "landed_to",
              "manual_install",
              "director", "private_files", "generated_files", "settled_files", "batches_at_once",
              "ci_server_error_minutes",
              "let_finish_minutes",
              "role_brief", "bookkeeping")
#: The keys only a project's own table holds, with no `defaults` form: what the project's
#: code is checked against belongs to that project.
PROJECT_KEYS = ("checklist", "watched_paths", "verifier_brief")
#: The roles a worker's brief is written for, the keys `role_brief` takes.
BRIEF_ROLES = ("build", "fix", "merge", "check")
#: A project's own table of the lanes it sends checks to, `[projects.<key>.lanes.<name>]`.
LANES_KEY = "lanes"
#: The table of the render settings, `[defaults.render]` and a project's
#: `[projects.<key>.render]`.
RENDER_KEY = "render"
#: The keys of `defaults.render`, each of which a project's render table may set too.
RENDER_KEYS = ("enabled", "paths", "widths", "dark_widths", "pages", "max_pages",
               "timeout_s")
#: The keys only a project's render table holds, each with what it reads when left out.
RENDER_PROJECT_KEYS = {"brief": (), "command": None, "memory_mib": None, "workers": None}
#: How a render page is named, in words, for a refusal to say.
PAGE_FORM = "<module> or <module>:<route>"
#: The keys of a lane, `[lanes.<name>]`, and of a project's use of one.
LANE_KEYS = ("shared_lock",)
PROJECT_LANE_KEYS = ("command", "scoped", "timeout_s", "memory_mib", "workers", "preflight",
                     "packages_max", "not_packages")
#: A machine's details, which the machines record keeps: a `[lanes.<name>]` holding one
#: is refused with the commands that move it there (`move_fix`). Each is
#: `moxi machines add`'s flag for it.
MOVED_LANE_KEYS = {"host": "--host", "moxi": "--moxi", "ssh": "--ssh",
                   "connect_timeout_s": "--connect-timeout-s"}
#: The module that keeps the machines record, and the interface rounds reads it at.
MACHINES = "machines"
MACHINES_INTERFACE = 1
#: The systems a stage may target (its `systems`): the machines record's system words
#: but Linux's, whose check is the build's own.
SYSTEMS = ("macos", "windows")
#: The switch of the watched-paths guard, a key of this machine's.
GUARD_SWITCH = "watched_paths_guard.enabled"

#: How a repo's builds land (`land`): each by its own finish, or through the repo's
#: queue, where a finish joins the queue and the lander merges.
LAND_FINISH = "finish"
LAND_QUEUE = "queue"
#: Where a queue project's build is checked (`check_by`): by the scoped check on this
#: machine; by CI, its tip pushed to CI's own ref and read under `ci.build_workflows`; or
#: in a cloud session, asked for here and read back from the branch the session pushes
#: its result to (`cloud_check`).
CHECK_BY_LOCAL = "local"
CHECK_BY_CI = "ci"
CHECK_BY_CLOUD = "cloud"
#: The names of `check_places` that are no lane's: this machine, and a cloud session.
PLACE_HERE = "here"
PLACE_CLOUD = "cloud"
#: The keys of a queue project's `cloud_check` table, each with what it reads when left
#: out: the template of the branch a check's code and result are pushed to, how long
#: `moxi rounds check --wait` reads it for, in seconds, the remote it is fetched from, and
#: which builds are checked here instead: one whose pick (`check.pick`) holds more than
#: `packages_max` packages (0 is no limit), or one of `not_packages`. `start` names the
#: cloud task (of the cloud module's `tasks`) that runs a check: with it a waiting check
#: pushes the code and starts the session itself (`cloud_send`), at most `at_once` of the
#: project's sessions going at a time from this machine, its push made with the variables
#: of `push_env` set; empty, rounds sends nothing. `full_wait_s` is how many seconds a check
#: that may go to the cloud waits for a place there before the machines named after it in
#: `check_places` are asked too, 0 asking them as soon as it has to wait.
CLOUD_CHECK_KEYS = {"branch": "claude/cloud-check-{slug}-{stage}-{tip8}", "wait_s": 4500,
                    "full_wait_s": 1800, "remote": "origin", "packages_max": 0,
                    "not_packages": (), "start": "", "at_once": 2, "push_env": {}}
#: The key of `cloud_check` beside `CLOUD_CHECK_KEYS` that reads as nothing when left out
#: (`cloud_split`): a table that has a check whose pick holds every package of its `with`
#: run in two parts, each by a session of the cloud task its `start` names.
CLOUD_SPLIT = "split"
#: The keys of `cloud_check.split`, each required: how many parts a check is run in
#: (`parts`, `CLOUD_SPLIT_PARTS` alone), the packages a build's pick must all hold for its
#: check to be split (`with`, at least one), and the cloud task that runs one part
#: (`start`).
CLOUD_SPLIT_KEYS = ("parts", "with", "start")
#: The one number of parts `cloud_check.split` takes.
CLOUD_SPLIT_PARTS = 2
#: The keys of a project's `cloud_build` table, each with what it reads when left out:
#: `start`, the cloud task (of the cloud module's `tasks`) a build is sent to, empty for no
#: build to go to the cloud by itself; `at_once`, how many cloud places the project's
#: builds may hold at once on this machine; `week_stop`, the percent of `account`'s
#: week of usage at or past which no build is placed in the cloud, 0 for no stop;
#: `account`, the usage account the task spends, as usage names it, needed where
#: `week_stop` is above 0; `wait_s`, how many seconds a sent session is waited for before
#: its place is given up; `branch`, the template of the branch the session pushes;
#: `push_env`, as `cloud_check`'s; `slices_max`, the most slices a build's brief may hold
#: and still go to the cloud, 0 for no limit; and `not_touches`, the words of a stage's
#: `touches` that keep its build here.
CLOUD_BUILD_KEYS = {"start": "", "at_once": 2, "week_stop": 0, "account": "",
                    "wait_s": 14400, "branch": "claude/cloud-build-{slug}-{stage}",
                    "push_env": {}, "slices_max": 0, "not_touches": ()}
#: What the `cloud_build.branch` template may hold, each filled in for the build: the
#: round's project and slug, and the stage in lower case.
CLOUD_BUILD_FIELDS = ("project", "slug", "stage")
#: What the `cloud_check.branch` template may hold, each filled in for the request: the
#: round's project and slug, the stage in lower case, and the first 8 characters of the
#: tip. `{tip8}` is required.
CLOUD_CHECK_FIELDS = ("project", "slug", "stage", "tip8")
#: When a queue project's finish merges the target for a drift re-check
#: (`drift_merge`): every time one is owed, or only when a trial merge of the tip and
#: the target conflicts on a path that is not generated.
DRIFT_MERGE_ALWAYS = "always"
DRIFT_MERGE_ON_CONFLICT = "on_conflict"
#: What `{base}` in a check's `scoped` command line is filled in with: the merge-base of
#: the build's tip and its target.
BASE_FIELD = "{base}"
#: The word of `ci.reach`'s command that becomes `--ignore PATH` for each bookkeeping path
#: of the change the rank reaches, or nothing when there is none; only a whole word.
IGNORE_FIELD = "{ignore}"
#: What `{memory_mib}` in a check's `command` and `scoped`, and in the `command` of
#: `ci.local`, `ci.retest` and a project's `render`, is filled in with: that table's own `memory_mib`.
MEMORY_FIELD = "{memory_mib}"
#: The least `memory_mib` a check may declare, in MiB.
MEMORY_MIB_MIN = 64
#: What `{workers}` in the same words is filled in with: that table's own `workers`, how
#: many test workers one run uses.
WORKERS_FIELD = "{workers}"
#: The keys of a project's check table that hold the memory figures of the scope its
#: commands run their tests in, in MiB: `{memory_high_mib}` and `{memory_max_mib}` in the
#: table's command lines are filled in with them, as `{workers}` is with `workers`.
SCOPE_MEMORY_KEYS = ("memory_high_mib", "memory_max_mib")
#: The core's two `memory_cap` keys a check's cap reads.
_CHECK_POLICY_KEYS = ("memory_cap.required", "memory_cap.checks")
#: The least and the most minutes `check_lock.stall_notice_minutes` takes.
STALL_NOTICE_MINUTES = (10, 1440)

#: What a finish action does.
MERGE = "merge"
PUSH = "push"
COMMAND = "command"
#: The finish of a repo that sets none: a local merge.
DEFAULT_FINISH = ({"do": MERGE},)

#: A project's own keys, which `defaults` does not hold, each with what it reads when the
#: project's table leaves it out. No `into` means the branch checked out at the repo's
#: root, and no `lock_ref` rounds' own name for the lock.
_PROJECT_ONLY = {"into": None, "land": LAND_FINISH, "check": None,
                 "check_by": CHECK_BY_LOCAL, "check_places": None, "cloud_build": None,
                 "cloud_check": None,
                 "ci": None, "finish": DEFAULT_FINISH,
                 "shared_paths": (), "drift_ignore": (), "drift_merge": DRIFT_MERGE_ALWAYS,
                 "keep_branch": False, "lock_ref": None, "manual_install": False,
                 "private_files": (), "generated_files": None, "settled_files": None,
                 "bookkeeping": None}

#: The keys of a project's `generated_files` table, and of its `settled_files`: the globs
#: of the paths its commands write, the command lines, and how long all of them together
#: may run.
GENERATED_KEYS = ("paths", "commands", "timeout_s")
#: How long a rebuild's commands may run in all where `generated_files` gives no
#: `timeout_s`, in seconds.
GENERATED_TIMEOUT_S = 300

#: How long the commands of `settled_files` may run in all where it gives no `timeout_s`,
#: in seconds.
SETTLED_TIMEOUT_S = 60


#: The setting that lists the projects tracked with rounds.
TRACKED = "tracked_projects"
#: The flow a new round of a tracked project opens with.
TRACK = "track"


def round_setting(settings, project: str, key: str):
    """The value of `key`, one of `ROUND_KEYS`, for a round whose home is `project`: the
    project's own, else the `defaults` value."""
    if key not in ROUND_KEYS:
        raise KeyError(f"{key!r} is not a setting read for a round")
    return _setting(settings, project, key)


def is_tracked(settings, project: str) -> bool:
    """Whether `project` is in `tracked_projects`, its key matched in any case."""
    wanted = project.casefold()
    return any(isinstance(one, str) and one.casefold() == wanted
               for one in settings[TRACKED])


def new_round_flow(settings, project: str) -> str:
    """The flow a round of `project` opens with when its opening names none: the
    project's own `flow`, else `TRACK` while the project is in `tracked_projects`, else
    `defaults.flow`."""
    own_table = project_table(settings, project)
    if "flow" in own_table:
        return own_table["flow"]
    if is_tracked(settings, project):
        return TRACK
    return settings["defaults.flow"]


def track(project: str, *, by: str) -> bool:
    """Put `project` in `tracked_projects` unless the list holds it in some case; gives
    whether it was put. Raises `ConfigError`, or `UnfencedTest` under a test whose
    rounds config directory no Moxi variable places."""
    from moxi import config

    if is_tracked(load(), project):
        return False
    config.add_item(MODULE, TRACKED, project, by=by)
    return True


def untrack(project: str, *, by: str) -> list[str]:
    """Take every spelling of `project` out of `tracked_projects`; gives the items taken
    out. Raises as `track` does."""
    from moxi import config

    wanted = project.casefold()
    found = [one for one in load()[TRACKED]
             if isinstance(one, str) and one.casefold() == wanted]
    for one in dict.fromkeys(found):
        config.remove_item(MODULE, TRACKED, one, by=by)
    return found


def build_setting(settings, repo: str, key: str):
    """The value of `key`, one of `BUILD_KEYS`, for a build in the project `repo`: the
    project's own, else the `defaults` value, else what the key reads when unset.
    `finish` is the list of actions with each one's `id` filled in. `brief` is the
    `defaults` lines, then the project's own; `role_brief` is, for each of
    `BRIEF_ROLES`, the same."""
    if key not in BUILD_KEYS:
        raise KeyError(f"{key!r} is not a setting read for a build")
    if key == "brief":
        return [*settings["defaults.brief"], *project_table(settings, repo).get(key, ())]
    if key == "role_brief":
        own_lines = project_table(settings, repo).get(key, {})
        return {role: [*settings["defaults.role_brief"].get(role, ()),
                       *own_lines.get(role, ())] for role in BRIEF_ROLES}
    value = _setting(settings, repo, key)
    return finish_actions(value) if key == "finish" else value


def render_settings(settings, repo: str) -> dict:
    """The render settings of the project `repo`, a copy: each key of `RENDER_KEYS` from
    the project's `[projects.<key>.render]` table, else from `defaults.render`, and each
    of `RENDER_PROJECT_KEYS` from the project's table, else what it reads when left out.
    """
    import copy

    own_table = project_table(settings, repo).get(RENDER_KEY)
    own_table = own_table if isinstance(own_table, Mapping) else {}
    found = {key: own_table[key] if key in own_table
             else settings[f"defaults.{RENDER_KEY}.{key}"] for key in RENDER_KEYS}
    found.update({key: own_table.get(key, unset)
                  for key, unset in RENDER_PROJECT_KEYS.items()})
    return {key: list(value) if isinstance(value, (list, tuple)) else value
            for key, value in copy.deepcopy(found).items()}


def has_render_command(settings, repo: str) -> bool:
    """Whether the project `repo`'s own render table gives a `command`, the argv that
    takes a build's screenshots for the render judge."""
    own_table = project_table(settings, repo).get(RENDER_KEY)
    return isinstance(own_table, Mapping) and bool(own_table.get("command"))


def page_problem(page) -> str | None:
    """What makes `page` no render page's name, or None when nothing does. A page is
    named `<module>`, or `<module>:<route>` for one view of it: the module is letters,
    digits, `.`, `_` and `-`, starting with a letter or a digit, and the route is
    text with no space or control character in it."""
    if not isinstance(page, str):
        return f"is {flows.kind_of(page)}, not a page's name"
    if not _PAGE.fullmatch(page):
        return f"is {page!r}, which is not {PAGE_FORM}"
    return None


def system_problem(system) -> str | None:
    """What makes `system` no system a stage may target, or None when nothing does."""
    if not isinstance(system, str):
        return f"is {flows.kind_of(system)}, not a system's name"
    if system not in SYSTEMS:
        return f"is {system!r}, which is not {' or '.join(SYSTEMS)}"
    return None


def target_machine(system: str) -> str | None:
    """The name of the first test machine of `system` the machines record holds that is
    reached over ssh, in the record's order; None when machines isn't installed, the
    record can't be read, or it holds none."""
    api = machines_api()
    if api is None:
        return None
    try:
        found = api.machines()
    except (api.RecordError, OSError):
        return None
    return next((one.name for one in found
                 if one.os == system and one.is_test and one.by_ssh), None)


def generated_files(settings, repo: str) -> dict | None:
    """The project `repo`'s `generated_files` table with `timeout_s` filled in where it
    is left out, or None when the project names no generated files."""
    found = build_setting(settings, repo, "generated_files")
    if not found:
        return None
    return {"paths": list(found["paths"]), "commands": list(found["commands"]),
            "timeout_s": found.get("timeout_s", GENERATED_TIMEOUT_S)}


def settled_files(settings, repo: str) -> dict | None:
    """The project `repo`'s `settled_files` table with `timeout_s` filled in where it is
    left out, or None when the project names none: the files its own commands settle in
    a merge before it is committed."""
    found = build_setting(settings, repo, "settled_files")
    if not found:
        return None
    return {"paths": list(found["paths"]), "commands": list(found["commands"]),
            "timeout_s": found.get("timeout_s", SETTLED_TIMEOUT_S)}


def has_merge_target(settings, repo: str) -> bool:
    """Whether `moxi rounds merge-target` has work in the project `repo`: it names
    `generated_files` or `settled_files`, which a merge made by hand would leave as git
    merged them."""
    return (generated_files(settings, repo) is not None
            or settled_files(settings, repo) is not None)


def project_setting(settings, project: str, key: str) -> list:
    """The value of `key`, one of `PROJECT_KEYS`, in the project `project`'s own table:
    a copy, empty when the table leaves it out."""
    import copy

    if key not in PROJECT_KEYS:
        raise KeyError(f"{key!r} is not a project's own setting")
    return copy.deepcopy(list(project_table(settings, project).get(key, ())))


def project_table(settings, project: str) -> dict:
    """The table of `settings` for the project `project`, empty when it has none. A
    table's name matches the key ignoring case, as the projects list matches a key."""
    wanted = project.casefold()
    for name, table in settings["projects"].items():
        if name.casefold() == wanted:
            return table
    return {}


def _setting(settings, project, key):
    import copy

    table = project_table(settings, project)
    if key in table:
        return table[key]
    if f"defaults.{key}" in settings:
        return settings[f"defaults.{key}"]
    value = _PROJECT_ONLY[key]
    return copy.deepcopy(list(value)) if isinstance(value, tuple) else value


def in_file(settings, key: str) -> bool:
    """Whether `key`'s value comes from the config file, by `Settings.source`."""
    return settings.source(key) == FILE


def memory_mib(table) -> int | None:
    """The `memory_mib` a check's table (the project's `check`, `ci.local`, `ci.retest`,
    or its `render`) declares: the most memory one run of its command holds, in MiB; None
    when it declares none."""
    if not isinstance(table, Mapping):
        return None
    value = table.get("memory_mib")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def fill_memory(words, table) -> list[str]:
    """`words` with `{memory_mib}` filled in with the `memory_mib` of `table`, the table
    the words come from; kept as written where it declares none."""
    found = memory_mib(table)
    if found is None:
        return [str(word) for word in words]
    return [str(word).replace(MEMORY_FIELD, str(found)) for word in words]


def workers(table) -> int | None:
    """The `workers` a check's table (the project's `check`, `ci.local`, `ci.retest`, its
    `render`, or a project's lane table) declares: how many test workers one run of its
    command uses; None when it declares none. It is read whatever the `check_lock` settings say."""
    return _whole(table, "workers")


def precheck_workers(table) -> int | None:
    """How many test workers one part of the pre-check of a project's check `table` uses:
    its `precheck_workers`, else its `workers`; None when it declares neither. It fills
    `{workers}` in `precheck_run` and is what a part declares to the check line."""
    found = _whole(table, "precheck_workers")
    return workers(table) if found is None else found


def _whole(table, key: str) -> int | None:
    """The whole number a check's `table` holds under `key`; None for anything else."""
    if not isinstance(table, Mapping):
        return None
    value = table.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def alone(table) -> bool:
    """Whether a check's table (the project's `check`, or `ci.local`) says its run must
    have the check lock to itself (`alone`): it starts only with no place held, and
    nothing starts beside it. False when it says nothing."""
    return isinstance(table, Mapping) and table.get("alone") is True


def fill_figures(words, table) -> list[str]:
    """`words` with `{memory_mib}`, `{workers}` and the scope's memory figures
    (`SCOPE_MEMORY_KEYS`) filled in from `table`, the table the words come from
    (`fill_memory`); each kept as written where it declares none."""
    return _fill_figures(words, table, workers(table))


def fill_precheck(words, table) -> list[str]:
    """The words of a check table's `precheck_run`, filled as `fill_figures` fills a
    command's, with `{workers}` the figure a part declares (`precheck_workers`)."""
    return _fill_figures(words, table, precheck_workers(table))


def _fill_figures(words, table, found: int | None) -> list[str]:
    filled = fill_memory(words, table)
    for key in SCOPE_MEMORY_KEYS:
        figure = _whole(table, key)
        if figure is not None:
            filled = [word.replace("{" + key + "}", str(figure)) for word in filled]
    if found is None:
        return filled
    return [word.replace(WORKERS_FIELD, str(found)) for word in filled]


def machines_api():
    """machines' API (`moxi_machines.api`) at the interface rounds reads, or None when
    machines isn't installed or can't be loaded."""
    from moxi import modules

    found = modules.load(MACHINES, interface=MACHINES_INTERFACE)
    return found.api if found.ok else None


def lane(settings, name: str) -> dict | None:
    """The lane `name` as rounds uses it: `machine`, the record's machine of that name
    (ignoring case); its `host`, `moxi` and `connect_timeout_s`, read from it; and
    `shared_lock`, from `[lanes.<name>]`, None when that table gives none. None when the
    lane can't be used, which `lane_absent` says why."""
    machine, _absent = _lane_machine(name)
    if machine is None:
        return None
    table = settings["lanes"].get(name)
    shared = table.get("shared_lock") if isinstance(table, Mapping) else None
    return {"machine": machine, "host": machine.host, "moxi": machine.moxi,
            "connect_timeout_s": machine.connect_timeout_s, "shared_lock": shared}


def lane_absent(settings, name: str) -> tuple[str, str] | None:
    """Why the lane `name` can't be used, and the command that fixes it, as `(reason,
    fix)`; None when it can (`lane` gives it). `settings` is taken for `lane`'s sake:
    the reason reads only the record."""
    return _lane_machine(name)[1]


def _lane_machine(name: str) -> tuple[object, tuple[str, str] | None]:
    """The record's machine named `name`, reached over ssh, with None; or None with why
    the lane can't be used and its fix."""
    from moxi import config

    api = machines_api()
    if api is None:
        return None, ("machines isn't installed, so no lane is used",
                      "moxi install machines")
    try:
        machine = api.machine(name)
    except config.ConfigError as exc:
        return None, (f"the machines record can't be read: {exc.problem}",
                      "moxi config machines check")
    if machine is None:
        return None, (f"the machines record has no machine {name}",
                      f"moxi machines add {name}")
    if not machine.by_ssh:
        return None, (f"the machine {machine.name} has reach none, so Moxi doesn't reach "
                      "it from here",
                      f"moxi machines set {machine.name} --reach ssh --host <host>")
    return machine, None


def project_lanes(settings, repo: str) -> dict[str, dict]:
    """The lanes the project `repo` sends checks to, by name in the order its
    `[projects.<key>.lanes.<name>]` tables name them, each that table (a copy)."""
    import copy

    found = project_table(settings, repo).get(LANES_KEY) or {}
    return {name: copy.deepcopy(dict(table)) for name, table in found.items()
            if isinstance(table, Mapping)}


def lane_notes(settings) -> list[str]:
    """For each project lane table that gives its own `command` or `scoped`, the
    project's words and the lane's under each other, with the line saying the lane's
    replace them there: two copies of a check's words, shown where they can drift."""
    lines: list[str] = []
    for project, table in settings["projects"].items():
        if not isinstance(table, Mapping):
            continue
        own_check = table.get("check") if isinstance(table.get("check"), Mapping) else {}
        for name, used in (table.get(LANES_KEY) or {}).items():
            given = [key for key in ("command", "scoped")
                     if isinstance(used, Mapping) and key in used]
            if not given:
                continue
            lines.append(f"note: [projects.{project}.{LANES_KEY}.{name}] gives its own "
                         f"words: on lane {name} these replace the project's")
            for key in given:
                width = len(key) + 9
                lines.append(f"  {'project ' + key:<{width}} {own_check.get(key, '(none)')}")
                lines.append(f"  {'lane ' + key:<{width}} {used[key]}")
    return lines


def render_notes(settings) -> list[str]:
    """A warning for each project table whose render judge is on (its `render.enabled`,
    else `defaults.render.enabled`) and that sets no `render.command`, so its builds that
    change web files are not judged; with no project table, one for `defaults.render`
    while it is on."""
    lines: list[str] = []
    said = "sets no render.command: its UI builds are not judged"
    for project, table in settings["projects"].items():
        if not isinstance(table, Mapping):
            continue
        if render_settings(settings, project)["enabled"] and not has_render_command(
                settings, project):
            lines.append(f"warning: projects.{project} {said}")
    if not settings["projects"] and settings[f"defaults.{RENDER_KEY}.enabled"]:
        lines.append(f"warning: defaults.{RENDER_KEY} is on and no project {said}; set "
                     "projects.<key>.render.command for a project whose pages an agent "
                     "should look at")
    return lines


def machine_notes(settings) -> list[str]:
    """A note for each project lane whose machine can't be used (`lane_absent`), or one
    note, when machines isn't installed and a project names a lane: the record is
    another module's, so what it lacks is never a refusal here."""
    named: dict[str, list[str]] = {}
    for project, table in settings["projects"].items():
        if not isinstance(table, Mapping) or not isinstance(table.get(LANES_KEY), Mapping):
            continue
        for name in table[LANES_KEY]:
            named.setdefault(name, []).append(project)
    if not named:
        return []
    if machines_api() is None:
        return [f"note: projects name lanes ({', '.join(named)}), and machines isn't "
                "installed, so no lane is used; fix: moxi install machines"]
    lines = []
    for name, projects in named.items():
        absent = lane_absent(settings, name)
        if absent is not None:
            where = ", ".join(f"[projects.{one}.{LANES_KEY}.{name}]" for one in projects)
            lines.append(f"note: lane {name} ({where}): {absent[0]}; fix: {absent[1]}")
    return lines


def finish_actions(actions) -> list[dict]:
    """The finish `actions` of a config, each a copy with its `id`: a merge's or a push's
    is its kind when it names none."""
    return [{**action, "id": action.get("id", action["do"])} for action in actions]


# --- what a project table may hold ------------------------------------------------------

def _check_project(file, name, table) -> None:
    key = f"projects.{name}"
    if not isinstance(table, dict):
        raise ConfigError(file, key, f"is {flows.kind_of(table)}, not a table",
                          f"write the project's settings as a [{key}] table")
    for other, value in table.items():
        where = f"{key}.{other}"
        if other == LANES_KEY:
            continue
        if other == RENDER_KEY:
            _check_project_render(file, where, value)
            continue
        if other not in ROUND_KEYS and other not in BUILD_KEYS and other not in PROJECT_KEYS:
            raise ConfigError(
                file, where, "is not a key of a project table",
                "remove it; a project table takes "
                + ", ".join((*ROUND_KEYS, *BUILD_KEYS, *PROJECT_KEYS, LANES_KEY,
                             RENDER_KEY)))
        if other in _PROJECT_ONLY or other in PROJECT_KEYS:
            _PROJECT_CHECKS[other](file, where, value)
        elif other != "dir":
            _check_as_default(file, where, other, value)
        if other == "stall_notice_minutes":
            _check_stall_minutes(file, where, value)
        if other == "ready_notice_days":
            _check_ready_days(file, where, value)
    if "ci" in table and "check" not in table:
        raise ConfigError(
            file, f"{key}.ci", "is set in a project that declares no check, and the full "
            "check is the way past a CI run that is red or absent",
            f'declare the full check too: check = {{ command = "...", timeout_s = N }} '
            f"in [{key}]")
    if table.get("land") == LAND_QUEUE and "scoped" not in (table.get("check") or {}):
        raise ConfigError(
            file, f"{key}.land", "is \"queue\" in a project whose check names no scoped "
            "command, and a queued build is checked by that command alone",
            f'give the check its scoped command too: check = {{ command = "...", '
            f'scoped = "... --base {BASE_FIELD}", timeout_s = N }} in [{key}]')
    if table.get("check_by") == CHECK_BY_CI:
        _check_by_ci(file, key, table)
    if table.get("check_by") == CHECK_BY_CLOUD:
        _check_by_cloud(file, key, table)
    if "cloud_check" in table and table.get("check_by") != CHECK_BY_CLOUD:
        raise ConfigError(
            file, f"{key}.cloud_check", f'is set in a project whose check_by is not '
            f'"{CHECK_BY_CLOUD}", so nothing reads it',
            f'set check_by = "{CHECK_BY_CLOUD}" in [{key}], or remove cloud_check')
    if "check_places" in table:
        _check_places_with(file, key, table)
    if (table.get("drift_merge") == DRIFT_MERGE_ON_CONFLICT
            and table.get("land") != LAND_QUEUE):
        raise ConfigError(
            file, f"{key}.drift_merge", f"is \"{DRIFT_MERGE_ON_CONFLICT}\" in a project "
            "whose land is not \"queue\", and only a queue's candidate runs CI on the "
            "merged tree that a finish without the merge leaves to it",
            f'set land = "queue" in [{key}], or drift_merge = "{DRIFT_MERGE_ALWAYS}"')
    if "sitting_at" in table:
        _check_sitting_at(file, f"{key}.sitting_at", table["sitting_at"])
    for cap in STAGE_CAPS:
        if cap in table:
            _check_stage_cap(file, f"{key}.{cap}", table[cap])
    for count, least in SMALL_FIXES_COUNTS.items():
        if count in table:
            _check_small_fixes_count(file, f"{key}.{count}", table[count], least)
    if "later_again_days" in table:
        _check_small_fixes_count(file, f"{key}.later_again_days", table["later_again_days"], 0)
    if "drive_fix_passes" in table:
        _check_small_fixes_count(file, f"{key}.drive_fix_passes", table["drive_fix_passes"],
                                 0)
    if "director" in table:
        _check_director(file, f"{key}.director", table["director"])
    if "landed_to" in table:
        _check_landed_to(file, f"{key}.landed_to", table["landed_to"])
    if "disposable" in table:
        _check_disposable(file, f"{key}.disposable", table["disposable"])
    if "batches_at_once" in table:
        _check_batches_at_once(file, f"{key}.batches_at_once",
                               table["batches_at_once"])
    if "ci_server_error_minutes" in table:
        _check_server_error_minutes(file, f"{key}.ci_server_error_minutes",
                                    table["ci_server_error_minutes"])
    if "let_finish_minutes" in table:
        _check_let_finish_minutes(file, f"{key}.let_finish_minutes",
                                  table["let_finish_minutes"])
    if "role_brief" in table:
        _check_role_brief(file, f"{key}.role_brief", table["role_brief"])
    if "dir" in table:
        _check_dir(file, f"{key}.dir", name, table["dir"])


def _check_as_default(file, where, name, value) -> None:
    """Hold a project's value of the `defaults` key `name` to the type the schema gives
    that key."""
    declared = schema().keys[f"defaults.{name}"]
    kind = declared.type
    if kind == "table":
        # A table's own check reads it, after this.
        return
    if kind == "list":
        _check_strings(file, where, value)
        return
    if kind == "enum":
        if value not in declared.values:
            raise ConfigError(file, where, f"is {value!r}, which it cannot be",
                              "use one of " + ", ".join(declared.values))
        return
    wanted = {"string": str, "bool": bool, "int": int}[kind]
    if not isinstance(value, wanted) or (kind == "int" and isinstance(value, bool)):
        raise ConfigError(file, where,
                          f"is {flows.kind_of(value)}, not {_KIND_WORDS[kind]}",
                          f"give {_KIND_WORDS[kind]}, as defaults.{name} takes")


def _check_project_render(file, where, value) -> None:
    """Hold a project's `[projects.<key>.render]` table to the keys it may set and to
    what each of them takes."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          f"write the project's render settings as a [{where}] table")
    for key, given in value.items():
        if key not in _RENDER_CHECKS:
            raise ConfigError(
                file, f"{where}.{key}", "is not a key of a project's render table",
                "remove it; a project's render table takes "
                + ", ".join((*RENDER_KEYS, *RENDER_PROJECT_KEYS)))
        _RENDER_CHECKS[key](file, f"{where}.{key}", given)


def _check_render_command(file, where, value) -> None:
    """A project's render command: the argv, a list of one or more words, none empty."""
    if (not isinstance(value, list) or not value
            or not all(isinstance(word, str) and word.strip() for word in value)):
        raise ConfigError(file, where, "is not a list of one or more words",
                          'give the argv that takes the screenshots, as ["my-shots", '
                          '"--out", "{shots}"], or remove it')


def _check_render_paths(file, where, value) -> None:
    _check_globs(file, where, value, every="so every commit would change a page")


def _check_widths(file, where, value, *, empty_ok: bool) -> None:
    """A list of viewport widths in CSS pixels: whole numbers from 1 up, each once;
    `empty_ok` says the list may be empty."""
    if not isinstance(value, list) or not all(
            isinstance(item, int) and not isinstance(item, bool) for item in value):
        raise ConfigError(file, where, "is not a list of whole numbers",
                          "give each width in CSS pixels, as [390, 1280]")
    if not value and not empty_ok:
        raise ConfigError(file, where, "is empty, so no page would be shot",
                          "give at least one width in CSS pixels, as [390, 1280]")
    for item in value:
        if item < 1:
            raise ConfigError(file, where, f"holds {item}, below 1",
                              "give each width in CSS pixels, from 1 up")
    twice = [item for item in dict.fromkeys(value) if value.count(item) > 1]
    if twice:
        raise ConfigError(file, where, f"holds {twice[0]} twice",
                          "give each width once")


def _check_pages(file, where, value) -> None:
    _check_strings(file, where, value)
    for page in value:
        problem = page_problem(page)
        if problem is not None:
            raise ConfigError(file, where, f"holds a page that {problem}",
                              f"name each page {PAGE_FORM}, as rounds or "
                              "rounds:proj-a/search")
    twice = [page for page in dict.fromkeys(value) if value.count(page) > 1]
    if twice:
        raise ConfigError(file, where, f"names {twice[0]} twice", "name each page once")


def _check_whole(file, where, value, *, least: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not an int",
                          f"give a whole number, at least {least}")
    if value < least:
        raise ConfigError(file, where, f"is {value}, below {least}",
                          f"give a whole number, at least {least}")


def _check_sitting_at(file, where, value) -> None:
    if value < 0:
        raise ConfigError(file, where, f"is {value}, below 0",
                          "give the count of open questions at which a sitting is "
                          "suggested, or 0 to suggest none")


def _check_stage_cap(file, where, value) -> None:
    if value < 0:
        raise ConfigError(file, where, f"is {value}, below 0",
                          "give the most a stage may declare, or 0 for no cap")


def _check_small_fixes_count(file, where, value, least: int) -> None:
    if value < least:
        raise ConfigError(file, where, f"is {value}, below {least}",
                          f"give a whole number from {least}")


def _check_small_fixes_range(settings, where: str, table) -> None:
    """Refuse a least number of small fixes above the most, as a project reads the
    two: its own value, else the default's."""
    least = table.get("small_fixes_least", settings["defaults.small_fixes_least"])
    most = table.get("small_fixes_most", settings["defaults.small_fixes_most"])
    if least > most:
        key = ("small_fixes_least" if "small_fixes_least" in table or not table
               else "small_fixes_most")
        raise ConfigError(settings.file, f"{where}.{key}",
                          f"makes the least small fixes of a group ({least}) more "
                          f"than the most ({most})",
                          "give small_fixes_least no more than small_fixes_most")


def _check_start_kind(settings, where: str, table) -> None:
    """Refuse a `start_kind` that names no configured kind: the `defaults` value (`table`
    None), or a project's own (`table`, its table). The shipped value, where nobody set
    it, is not refused, since a `[kinds]` table replaces the shipped one whole: the
    self-start then finds no kind there and goes in with none."""
    if table is not None:
        if not isinstance(table, dict) or "start_kind" not in table:
            return
        value = table["start_kind"]
    elif settings.source("defaults.start_kind") == DEFAULT:
        return
    else:
        value = settings["defaults.start_kind"]
    kinds = settings["kinds"]
    if isinstance(value, str) and value in kinds:
        return
    listed = ", ".join(kinds) or "none"
    raise ConfigError(settings.file, f"{where}.start_kind",
                      f"is {value!r}, which names no configured kind",
                      f"name one of the kinds: {listed}")


def _check_director(file, where, value) -> None:
    """The director's comms name: empty, or a name with a lead's name's shape."""
    from . import leads

    if value and not leads.is_name(value):
        raise ConfigError(file, where, f"is {value!r}, which is not a comms name",
                          "give the director's comms name: letters, digits, . _ -, and "
                          'at most one @scope; or "" to name nobody')


def _check_landed_to(file, where, value) -> None:
    """The names told the Landed line: each a comms name, a lead's name's shape."""
    from . import leads

    for one in value:
        if not leads.is_name(one):
            raise ConfigError(file, where, f"holds {one!r}, which is not a comms name",
                              "list comms names: letters, digits, . _ -, and at most one "
                              "@scope each; or [] to tell nobody")


def _check_land(file, where, value) -> None:
    if value not in (LAND_FINISH, LAND_QUEUE):
        raise ConfigError(file, where, f"is {value!r}, which it cannot be",
                          f'use "{LAND_FINISH}" (each build lands by its own finish) or '
                          f'"{LAND_QUEUE}" (a finish joins the repo\'s queue)')


def _check_check_by(file, where, value) -> None:
    if value not in (CHECK_BY_LOCAL, CHECK_BY_CI, CHECK_BY_CLOUD):
        raise ConfigError(file, where, f"is {value!r}, which it cannot be",
                          f'use "{CHECK_BY_LOCAL}" (the scoped check runs on this machine), '
                          f'"{CHECK_BY_CI}" (the tip is pushed to ci.ref and CI\'s run '
                          f'of ci.build_workflows is read) or "{CHECK_BY_CLOUD}" (a check '
                          "is asked of a cloud session and its result read from the branch "
                          "cloud_check names)")


def _check_by_cloud(file, key, table) -> None:
    """`check_by = "cloud"` is read only in a queue project. It needs no `ci` table: the
    check's code and result travel on the branch `cloud_check.branch` names."""
    if table.get("land") != LAND_QUEUE:
        raise ConfigError(
            file, f"{key}.check_by", f'is "{CHECK_BY_CLOUD}" in a project whose land is '
            'not "queue", and only a queue project\'s build is checked in the cloud',
            f'set land = "queue" in [{key}], or remove check_by')


def _check_cloud_check(file, where, value) -> None:
    if not isinstance(value, dict):
        raise ConfigError(file, where, "is not a table",
                          'give it as a table: cloud_check = { branch = "claude/cloud-check-'
                          '{slug}-{stage}-{tip8}", wait_s = 4500 }')
    for other in value:
        if other not in CLOUD_CHECK_KEYS and other != CLOUD_SPLIT:
            raise ConfigError(file, f"{where}.{other}", "is not a key of cloud_check",
                              "remove it; cloud_check takes "
                              + ", ".join([*CLOUD_CHECK_KEYS, CLOUD_SPLIT]))
    if "branch" in value:
        _check_cloud_branch(file, f"{where}.branch", value["branch"])
    if "wait_s" in value:
        found = value["wait_s"]
        if isinstance(found, bool) or not isinstance(found, int | float) or found <= 0:
            raise ConfigError(file, f"{where}.wait_s", f"is {found!r}, not a number of "
                              "seconds above 0",
                              "give how long moxi rounds check --wait reads for a result, "
                              "in seconds: 4500 by default")
    if "full_wait_s" in value:
        found = value["full_wait_s"]
        if isinstance(found, bool) or not isinstance(found, int | float) or found < 0:
            raise ConfigError(file, f"{where}.full_wait_s", f"is {found!r}, not a number "
                              "of seconds, 0 or more",
                              "give how long a check waits for a place in the cloud before "
                              "the machines named after it are asked too, in seconds: 1800 "
                              "by default, 0 to ask them at once")
    if "remote" in value:
        _check_string(file, f"{where}.remote", value["remote"], "a git remote's name")
    if "packages_max" in value:
        _check_packages_max(file, f"{where}.packages_max", value["packages_max"],
                            "a build checked in the cloud may touch")
    if "not_packages" in value:
        _check_not_packages(file, f"{where}.not_packages", value["not_packages"])
    if "start" in value and not isinstance(value["start"], str):
        raise ConfigError(file, f"{where}.start", f"is {value['start']!r}, not a cloud "
                          "task's name", "name one of the cloud module's tasks, or leave "
                          "it empty for rounds to start no session")
    if "at_once" in value:
        found = value["at_once"]
        if isinstance(found, bool) or not isinstance(found, int) or found < 1:
            raise ConfigError(file, f"{where}.at_once", f"is {found!r}, not a whole "
                              "number of sessions, 1 or more",
                              "give how many of the project's cloud sessions this machine "
                              "may have going at once")
    if "push_env" in value:
        _check_push_env(file, f"{where}.push_env", value["push_env"])
    if CLOUD_SPLIT in value:
        _check_cloud_split(file, f"{where}.{CLOUD_SPLIT}", value[CLOUD_SPLIT])


def _check_cloud_split(file, where, value) -> None:
    """`cloud_check.split`: a table of `CLOUD_SPLIT_KEYS`, each given, `parts` being
    `CLOUD_SPLIT_PARTS`, `with` a list of at least one package's name and `start` a cloud
    task's name. An empty table splits nothing."""
    example = (f'split = {{ parts = {CLOUD_SPLIT_PARTS}, with = ["launcher", "ui"], '
               'start = "check-part" }')
    if not isinstance(value, dict):
        raise ConfigError(file, where, "is not a table", f"give it as a table: {example}")
    if not value:
        return
    for other in value:
        if other not in CLOUD_SPLIT_KEYS:
            raise ConfigError(file, f"{where}.{other}", "is not a key of cloud_check.split",
                              "remove it; split takes " + ", ".join(CLOUD_SPLIT_KEYS))
    for key in CLOUD_SPLIT_KEYS:
        if key not in value:
            raise ConfigError(file, f"{where}.{key}", "is missing, and split needs "
                              + ", ".join(CLOUD_SPLIT_KEYS), f"give all three: {example}")
    parts = value["parts"]
    if (isinstance(parts, bool) or not isinstance(parts, int)
            or parts != CLOUD_SPLIT_PARTS):
        raise ConfigError(file, f"{where}.parts", f"is {parts!r}, and a check is split in "
                          f"{CLOUD_SPLIT_PARTS} parts alone",
                          f"give parts = {CLOUD_SPLIT_PARTS}, or remove split")
    named = value["with"]
    if not isinstance(named, list) or not all(
            isinstance(one, str) and one.strip() for one in named):
        raise ConfigError(file, f"{where}.with", "is not a list of packages' names",
                          'name each as check.pick prints it: with = ["launcher", "ui"]')
    if not named:
        raise ConfigError(file, f"{where}.with", "is empty, so it would split every check",
                          "name the packages a build's pick must all hold for its check "
                          'to be split: with = ["launcher", "ui"]')
    start = value["start"]
    if not isinstance(start, str) or not start.strip():
        raise ConfigError(file, f"{where}.start", f"is {start!r}, not a cloud task's name",
                          "name the cloud module's task that runs one part of a check")


def cloud_split(settings, repo: str) -> dict | None:
    """The repo's `cloud_check.split` table, None where it sets none or an empty one."""
    table = build_setting(settings, repo, "cloud_check")
    found = table.get(CLOUD_SPLIT) if isinstance(table, Mapping) else None
    return dict(found) if isinstance(found, Mapping) and found else None


def _check_push_env(file, where, value) -> None:
    if not isinstance(value, dict) or not all(
            name.strip() and "=" not in name and isinstance(one, str)
            and "\0" not in name + one for name, one in value.items()):
        raise ConfigError(file, where, "is not a table of environment variables",
                          "give each variable's name and its text: "
                          'push_env = { NAME = "text" }')


def _check_cloud_build(file, where, value) -> None:
    """A project's `cloud_build` table: each key one of `CLOUD_BUILD_KEYS`, of its kind,
    each number finite, and an `account` wherever `week_stop` is above 0."""
    from .design_block import TOUCHES

    if not isinstance(value, dict):
        raise ConfigError(file, where, "is not a table",
                          'give it as a table: cloud_build = { start = "<cloud task>" }')
    for other in value:
        if other not in CLOUD_BUILD_KEYS:
            raise ConfigError(file, f"{where}.{other}", "is not a key of cloud_build",
                              "remove it; cloud_build takes " + ", ".join(CLOUD_BUILD_KEYS))
    if "start" in value and not isinstance(value["start"], str):
        raise ConfigError(file, f"{where}.start", f"is {value['start']!r}, not a cloud "
                          "task's name", "name one of the cloud module's tasks, or leave "
                          "it empty for no build to go to the cloud by itself")
    if "at_once" in value:
        found = value["at_once"]
        if isinstance(found, bool) or not isinstance(found, int) or found < 1:
            raise ConfigError(file, f"{where}.at_once", f"is {found!r}, not a whole "
                              "number of places, 1 or more",
                              "give how many cloud places the project's builds may hold "
                              "at once on this machine")
    if "week_stop" in value:
        found = value["week_stop"]
        if (isinstance(found, bool) or not isinstance(found, int | float)
                or not 0 <= found <= 100):
            raise ConfigError(file, f"{where}.week_stop", f"is {found!r}, not a percent "
                              "from 0 to 100", "give the percent of the account's week "
                              "at which no build is placed in the cloud, or 0 for no stop")
    if "account" in value and not isinstance(value["account"], str):
        raise ConfigError(file, f"{where}.account", f"is {value['account']!r}, not a "
                          "usage account's name", "name the usage account the cloud task "
                          "spends, as usage names it, or leave it out")
    if value.get("week_stop") and not str(value.get("account") or "").strip():
        raise ConfigError(file, f"{where}.week_stop", "is above 0 in a cloud_build that "
                          "names no account, so no week could be read",
                          "name the usage account the cloud task spends in account, as "
                          "usage names it, or set week_stop = 0")
    if "wait_s" in value:
        found = value["wait_s"]
        if (isinstance(found, bool) or not isinstance(found, int | float)
                or not math.isfinite(found) or found <= 0):
            raise ConfigError(file, f"{where}.wait_s", f"is {found!r}, not a finite "
                              "number of seconds above 0",
                              "give how long a sent session is waited for, in seconds: "
                              "14400 by default")
    if "branch" in value:
        _check_cloud_build_branch(file, f"{where}.branch", value["branch"])
    if "push_env" in value:
        _check_push_env(file, f"{where}.push_env", value["push_env"])
    if "slices_max" in value:
        found = value["slices_max"]
        if isinstance(found, bool) or not isinstance(found, int) or found < 0:
            raise ConfigError(file, f"{where}.slices_max", f"is {found!r}, not a whole "
                              "number of slices, 0 or more",
                              "give the most slices a build sent to the cloud may hold, "
                              "or 0 for no limit")
    if "not_touches" in value:
        found = value["not_touches"]
        if not isinstance(found, list) or not all(one in TOUCHES for one in found):
            raise ConfigError(file, f"{where}.not_touches", "is not a list of the words "
                              "a stage's touches holds",
                              "name each of " + ", ".join(TOUCHES) + " that keeps a "
                              'build here: not_touches = ["harness"]')


def _check_cloud_build_branch(file, where, value) -> None:
    """A `cloud_build.branch` template: text whose placeholders are `CLOUD_BUILD_FIELDS`,
    and that names no ref another workflow pushes or runs on: no `main`, nothing under
    `ci/` or `ci-full/`, and no queue candidate's shape."""
    from . import queue_file

    if not isinstance(value, str) or not value.strip():
        raise ConfigError(file, where, "is not a branch name's template",
                          'give one such as "claude/cloud-build-{slug}-{stage}"')
    named = re.findall(r"\{([^{}]*)\}", value)
    unknown = sorted(set(named) - set(CLOUD_BUILD_FIELDS))
    if unknown:
        raise ConfigError(file, where, f"names {', '.join(unknown)}, which no build "
                          "fills in", "use only " + ", ".join(
                              f"{{{one}}}" for one in CLOUD_BUILD_FIELDS))
    fixed = value.split("{", 1)[0]
    if (value == "main" or fixed.startswith(("ci/", "ci-full/"))
            or fixed.startswith(queue_file.BRANCH_PREFIX)):
        raise ConfigError(file, where, "names a branch another workflow pushes or runs "
                          "on: main, ci/, ci-full/ or a queue candidate's",
                          'start it elsewhere, as "claude/cloud-build-" does')


def cloud_build(settings, repo: str) -> dict:
    """The repo's `cloud_build` table with each key of `CLOUD_BUILD_KEYS` it leaves out
    read as its default."""
    found = build_setting(settings, repo, "cloud_build")
    return {**CLOUD_BUILD_KEYS, **(found if isinstance(found, Mapping) else {})}


def _check_packages_max(file, where, value, what: str) -> None:
    """Refuse a limit on a pick's packages that is no whole number of 0 or more; `what`
    says, after "the most packages", what it limits."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of packages, "
                          "0 or more", f"give the most packages {what}, or 0 for no limit")


def _check_not_packages(file, where, value) -> None:
    if not isinstance(value, list) or not all(
            isinstance(one, str) and one.strip() for one in value):
        raise ConfigError(file, where, "is not a list of packages' names",
                          'name each as check.pick prints it: not_packages = ["core"]')


def _check_check_places(file, where, value) -> None:
    """`check_places` by itself: a list of names, at least one, none given twice. What
    each name is, `_check_places_with` reads."""
    example = f'name them in order, such as check_places = ["<lane>", "{PLACE_HERE}"]'
    if not isinstance(value, list) or not all(
            isinstance(one, str) and one.strip() for one in value):
        raise ConfigError(file, where, "is not a list of places' names", example)
    if not value:
        raise ConfigError(file, where, "is empty, so the project's check could run nowhere",
                          f"{example}, or remove it")
    twice = [one for at, one in enumerate(value) if one in value[:at]]
    if twice:
        raise ConfigError(file, where, f"names {twice[0]} twice, and a place has one "
                          "position in the order", f"name {twice[0]} once")


def _check_places_with(file, key, table) -> None:
    """A project's `check_places` beside its other keys: each name is `PLACE_HERE`,
    `PLACE_CLOUD` or one of its lane tables', and no lane takes the name of a place that
    is none. The cloud is named exactly where `check_by` has the builds checked there, by
    sessions rounds starts itself; a project checked by CI has no such list."""
    where, places = f"{key}.check_places", table["check_places"]
    by = table.get("check_by")
    if by == CHECK_BY_CI:
        raise ConfigError(
            file, where, f'is set in a project whose check_by is "{CHECK_BY_CI}", and CI '
            "is the only place such a project's builds are checked",
            f'remove it, or set check_by = "{CHECK_BY_LOCAL}" in [{key}]')
    if by == CHECK_BY_CLOUD and PLACE_CLOUD not in places:
        raise ConfigError(
            file, where, f'leaves out "{PLACE_CLOUD}" in a project whose check_by is '
            f'"{CHECK_BY_CLOUD}"',
            f'name "{PLACE_CLOUD}" in it where it belongs in the order, or set check_by = '
            f'"{CHECK_BY_LOCAL}" in [{key}] and remove cloud_check')
    if PLACE_CLOUD in places and by != CHECK_BY_CLOUD:
        raise ConfigError(
            file, where, f'names "{PLACE_CLOUD}" in a project whose check_by is not '
            f'"{CHECK_BY_CLOUD}"',
            f'set check_by = "{CHECK_BY_CLOUD}" in [{key}], or take "{PLACE_CLOUD}" out '
            "of it")
    if PLACE_CLOUD in places and not (table.get("cloud_check") or {}).get("start"):
        raise ConfigError(
            file, where, f'names "{PLACE_CLOUD}", and {key}.cloud_check.start names no '
            "cloud task, so rounds could start no session there",
            f"name the cloud task in cloud_check.start in [{key}], or remove check_places")
    lanes = table.get(LANES_KEY)
    lanes = lanes if isinstance(lanes, Mapping) else {}
    for name in lanes:
        if name.casefold() in (PLACE_HERE, PLACE_CLOUD):
            raise ConfigError(
                file, f"{key}.{LANES_KEY}.{name}", f'is a lane named "{name}", and '
                f'check_places reads "{PLACE_HERE}" as this machine and "{PLACE_CLOUD}" '
                "as a cloud session",
                f"give the machine another name in the machines record and in this table, "
                f"or remove {where}")
    for one in places:
        if one not in (PLACE_HERE, PLACE_CLOUD) and one not in lanes:
            raise ConfigError(
                file, where, f'names "{one}", which is neither "{PLACE_HERE}" nor '
                f'"{PLACE_CLOUD}" nor a lane the project has a table for'
                + (f" ({', '.join(lanes)})" if lanes else ""),
                f"add a [{key}.{LANES_KEY}.{one}] table, or take {one} out of it")


def _check_cloud_branch(file, where, value) -> None:
    """A `cloud_check.branch` template: text whose placeholders are `CLOUD_CHECK_FIELDS`,
    `{tip8}` among them, and that names no ref another workflow pushes or runs on: no
    `main`, nothing under `ci/` or `ci-full/`, and no queue candidate's shape."""
    from . import queue_file

    if not isinstance(value, str) or not value.strip():
        raise ConfigError(file, where, "is not a branch name's template",
                          'give one such as "claude/cloud-check-{slug}-{stage}-{tip8}"')
    named = re.findall(r"\{([^{}]*)\}", value)
    unknown = sorted(set(named) - set(CLOUD_CHECK_FIELDS))
    if unknown:
        raise ConfigError(file, where, f"names {', '.join(unknown)}, which no request "
                          "fills in", "use only " + ", ".join(
                              f"{{{one}}}" for one in CLOUD_CHECK_FIELDS))
    if "tip8" not in named:
        raise ConfigError(file, where, "has no {tip8}, so two tips would share a branch",
                          'put {tip8} in it: "claude/cloud-check-{slug}-{stage}-{tip8}"')
    fixed = value.split("{", 1)[0]
    if (value == "main" or fixed.startswith(("ci/", "ci-full/"))
            or fixed.startswith(queue_file.BRANCH_PREFIX)):
        raise ConfigError(file, where, "names a branch another workflow pushes or runs "
                          "on: main, ci/, ci-full/ or a queue candidate's",
                          'start it elsewhere, as "claude/cloud-check-" does')


def cloud_check(settings, repo: str) -> dict:
    """The repo's `cloud_check` table with each key of `CLOUD_CHECK_KEYS` it leaves out
    read as its default."""
    found = build_setting(settings, repo, "cloud_check")
    return {**CLOUD_CHECK_KEYS, **(found if isinstance(found, Mapping) else {})}


def _check_by_ci(file, key, table) -> None:
    """`check_by = "ci"` is read only in a queue project whose `ci` names a `ref` and the
    `build_workflows` a build's check reads."""
    where = f"{key}.check_by"
    if table.get("land") != LAND_QUEUE:
        raise ConfigError(
            file, where, f'is "{CHECK_BY_CI}" in a project whose land is not "queue", and '
            "only a queue project's build is checked by CI this way",
            f'set land = "queue" in [{key}], or remove check_by; a project that lands '
            "by its own finish is checked by CI through its ci table alone")
    found = table.get("ci")
    if not isinstance(found, dict) or "ref" not in found:
        raise ConfigError(
            file, where, f'is "{CHECK_BY_CI}" in a project whose ci names no ref, and a '
            "build's tip is pushed to CI's own ref to be checked",
            f'name one in [{key}.ci]: ref = "ci/{{branch}}", remote = "origin"')
    if not found.get("build_workflows"):
        raise ConfigError(
            file, where, f'is "{CHECK_BY_CI}" in a project whose ci names no '
            "build_workflows, so nothing would be read for a build's check",
            f"name the workflow a build's check runs in [{key}.ci]: build_workflows = "
            '[".github/workflows/check.yml"]')


def _check_drift_merge(file, where, value) -> None:
    if value not in (DRIFT_MERGE_ALWAYS, DRIFT_MERGE_ON_CONFLICT):
        raise ConfigError(file, where, f"is {value!r}, which it cannot be",
                          f'use "{DRIFT_MERGE_ALWAYS}" (a drift re-check owed is a merge '
                          f'of the target and a re-check) or "{DRIFT_MERGE_ON_CONFLICT}" '
                          "(in a queue project, only when a trial merge conflicts on a "
                          "path that is not generated)")


def _check_grace(file, where, value) -> None:
    if value < 1:
        raise ConfigError(file, where, f"is {value}, below 1",
                          "give the hours nothing in a leftover folder must have changed "
                          "before the sweep takes it, 1 or more")


def _check_at_once(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 1",
                          "give how many runs may hold the check lock at once: 1, or 2 "
                          "where two checks fit in memory")


def _check_batches_at_once(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 1",
                          "give how many merge-queue batches may run at once: 1 or more")


#: What a level's `runs` may say, in the order the levels read: a level that runs alone
#: stands before every batched one, and a level that never runs after them.
LEVEL_RUNS = ("alone", "batched", "never")
#: What a level that asks does while the operator's answer is not on record.
LEVEL_UNANSWERED = ("below", "target-red", "reason", "wait")
#: The keys of a `[levels.<name>]` table.
LEVEL_KEYS = ("order", "runs", "lands_while_paused", "asks", "unanswered", "plain", "doc")
#: The keys of a `[kinds.<name>]` table.
KIND_KEYS = ("level", "doc", "rank", "needs_target_red", "needs_ruling", "names_unblocked",
             "unblocks_level")
#: The range of a build's rank within its level, higher first.
RANK_MIN, RANK_MAX = -99, 99
#: A level's or a kind's name: lower-case letters, digits and dashes.
_TABLE_NAME = re.compile(r"[a-z0-9-]+")


def _check_names(file, where, value, what: str) -> None:
    """`value` is a table of `[<where>.<name>]` tables, at least one, each named in
    lower-case letters, digits and dashes."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          f"write each {what} as a [{where}.<name>] table")
    if not value:
        raise ConfigError(file, where, f"is empty, so it names no {what}",
                          f"give at least one [{where}.<name>] table, or remove [{where}] "
                          "to read the shipped default")
    for name in value:
        if not _TABLE_NAME.fullmatch(name):
            raise ConfigError(file, f"{where}.{name}", f"is not a {what}'s name",
                              "name it in lower-case letters, digits and dashes")


def _check_levels(file, where, value) -> None:
    _check_names(file, where, value, "level")
    seen: dict[int, str] = {}
    for name, level in value.items():
        here = f"{where}.{name}"
        _check_table_keys(file, here, level, LEVEL_KEYS, "level")
        order = level.get("order")
        if isinstance(order, bool) or not isinstance(order, int) or order < 1:
            raise ConfigError(file, f"{here}.order",
                              "is missing" if order is None
                              else f"is {order!r}, not a whole number of at least 1",
                              "give the level's place in every line: 1 stands first")
        if order in seen:
            raise ConfigError(file, f"{here}.order",
                              f"is {order}, the order of [{where}.{seen[order]}] too",
                              "give each level an order of its own")
        seen[order] = name
        runs = level.get("runs")
        if runs not in LEVEL_RUNS:
            raise ConfigError(file, f"{here}.runs",
                              "is missing" if runs is None
                              else f"is {runs!r}, not one of {', '.join(LEVEL_RUNS)}",
                              "say how its builds run: alone (through CI by itself), "
                              "batched, or never (until released)")
        for flag in ("lands_while_paused", "asks", "plain"):
            if flag in level:
                _check_bool(file, f"{here}.{flag}", level[flag])
        if "doc" in level:
            _check_line(file, f"{here}.doc", level["doc"], "what the level is for")
        if runs == "never":
            for flag in ("asks", "lands_while_paused"):
                if level.get(flag):
                    raise ConfigError(
                        file, f"{here}.{flag}",
                        "is on a level that never runs, which nothing would read",
                        f"remove {flag} from [{here}]")
        if "unanswered" in level:
            if not level.get("asks"):
                raise ConfigError(file, f"{here}.unanswered",
                                  "is on a level that doesn't ask, so no answer is waited on",
                                  f"remove it, or give [{here}] asks = true")
            if level["unanswered"] not in LEVEL_UNANSWERED:
                raise ConfigError(file, f"{here}.unanswered",
                                  f"is {level['unanswered']!r}, not one of "
                                  + ", ".join(LEVEL_UNANSWERED),
                                  "say what a build does while the answer is not on "
                                  "record; left out it reads below")
    plain = [name for name, level in value.items() if level.get("plain")]
    if len(plain) != 1:
        raise ConfigError(file, where,
                          f"has {len(plain)} plain levels ({', '.join(plain) or 'none'}): "
                          "exactly one level is plain, the level of a build nothing sets "
                          "one for",
                          "give plain = true to exactly one batched level")
    if value[plain[0]]["runs"] != "batched":
        raise ConfigError(file, f"{where}.{plain[0]}.plain",
                          "is on a level that doesn't run batched: the plain level is "
                          "batched", f"give [{where}.{plain[0]}] runs = \"batched\", or "
                          "make a batched level plain")
    if value[plain[0]].get("asks"):
        raise ConfigError(file, f"{where}.{plain[0]}.asks",
                          "is on the plain level: the plain level never asks, so a build "
                          "whose level waits on an answer always has a level to stand at",
                          f"remove asks from [{where}.{plain[0]}]")
    never = [name for name, level in value.items() if level["runs"] == "never"]
    if len(never) != 1:
        raise ConfigError(file, where,
                          f"has {len(never)} levels that run never "
                          f"({', '.join(never) or 'none'}): exactly one level runs never, "
                          "the level a parked stage reads as",
                          "give runs = \"never\" to exactly one level")
    ordered = sorted(value, key=lambda name: value[name]["order"])
    for before, after in zip(ordered, ordered[1:]):
        if (LEVEL_RUNS.index(value[before]["runs"])
                > LEVEL_RUNS.index(value[after]["runs"])):
            raise ConfigError(file, f"{where}.{after}.order",
                              f"puts {after} ({value[after]['runs']}) after {before} "
                              f"({value[before]['runs']}): the levels read alone, then "
                              "batched, then never, by order",
                              "order the levels that run alone first and the one that "
                              "runs never last")


def _check_kinds(file, where, value, levels) -> None:
    _check_names(file, where, value, "kind")
    known = ", ".join(sorted(levels, key=lambda name: levels[name]["order"]))
    for name, kind in value.items():
        here = f"{where}.{name}"
        _check_table_keys(file, here, kind, KIND_KEYS, "kind")
        for key in ("level", "unblocks_level"):
            if key == "level" or key in kind:
                level = kind.get(key)
                if level not in levels:
                    raise ConfigError(file, f"{here}.{key}",
                                      "is missing" if level is None
                                      else f"is {level!r}, which names no configured level",
                                      f"name one of the levels: {known}")
        for flag in ("needs_target_red", "needs_ruling", "names_unblocked"):
            if flag in kind:
                _check_bool(file, f"{here}.{flag}", kind[flag])
        if "unblocks_level" in kind and not kind.get("names_unblocked"):
            raise ConfigError(file, f"{here}.unblocks_level",
                              "is on a kind that doesn't name what it unblocks",
                              f"give [{here}] names_unblocked = true, or remove it")
        rank = kind.get("rank", 0)
        if isinstance(rank, bool) or not isinstance(rank, int) or not (
                RANK_MIN <= rank <= RANK_MAX):
            raise ConfigError(file, f"{here}.rank",
                              f"is {rank!r}, not a whole number from {RANK_MIN} to "
                              f"{RANK_MAX}",
                              "give where a build of the kind starts in its level, higher "
                              "first; left out it is 0")
        if "doc" in kind:
            _check_line(file, f"{here}.doc", kind["doc"], "what the kind is for")


def _check_server_error_minutes(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 0",
                          "give how many minutes a lander reads a candidate's CI again "
                          "through server errors before it pauses: 0 or more")


#: The most minutes `let_finish_minutes` may say.
LET_FINISH_MINUTES_MAX = 240


def _check_let_finish_minutes(file, where, value) -> None:
    if (isinstance(value, bool) or not isinstance(value, int)
            or not 0 <= value <= LET_FINISH_MINUTES_MAX):
        raise ConfigError(file, where, f"is {value!r}, not a whole number from 0 to "
                          f"{LET_FINISH_MINUTES_MAX}",
                          "give how many minutes of CI left a running batch may have to "
                          "finish under the critical hold: 0 to "
                          f"{LET_FINISH_MINUTES_MAX}")


def _check_stall_minutes(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 10 <= value <= 1440:
        raise ConfigError(file, where,
                          f"is {value!r}, not a whole number from 10 through 1440",
                          "give how many unchanged minutes make a round step stalled, "
                          "from 10 through 1440")


def _check_ready_days(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 90:
        raise ConfigError(file, where,
                          f"is {value!r}, not a whole number from 0 through 90",
                          "give how many days a stage may read ready with nobody on it "
                          "before the ready list names it, from 0 through 90, where 0 "
                          "sends no list")


def _check_need(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 0",
                          "give the free memory a second run needs, in MiB, or 0 for the "
                          "sum of the runs' memory_mib")


def _check_peaks(settings) -> None:
    """The check lock's headroom figures are whole numbers of at least 0, and its peak
    figures at least 1, `peak_min_runs` at most `peak_runs`."""
    file = settings.file
    for key, fix in (("reserve_mib", "give the memory available memory counts that a "
                      "check can't be given, in MiB, or 0"),
                     ("growth_mib", "give the memory kept for the rest of the machine to "
                      "grow while a check runs, in MiB, or 0")):
        value = settings[f"check_lock.{key}"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ConfigError(file, f"check_lock.{key}",
                              f"is {value!r}, not a whole number of at least 0", fix)
    runs = settings["check_lock.peak_runs"]
    for key in ("peak_runs", "peak_min_runs"):
        value = settings[f"check_lock.{key}"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ConfigError(file, f"check_lock.{key}",
                              f"is {value!r}, not a whole number of at least 1",
                              "give how many of a check's newest peaks are "
                              + ("kept and read" if key == "peak_runs" else
                                 "needed before they are read") + ": 1 or more")
    least = settings["check_lock.peak_min_runs"]
    if least > runs:
        raise ConfigError(file, "check_lock.peak_min_runs",
                          f"is {least}, above check_lock.peak_runs ({runs}), so no "
                          "figure would ever be read",
                          f"give at most {runs}, or raise check_lock.peak_runs")


def _check_workers_max(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 0",
                          "give how many test workers the running checks may use "
                          "together, or 0 for no budget")


def _check_disk_need(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 0",
                          "give the free disk, in MiB, a run beside others needs where it "
                          "runs, or 0 to read no disk")


def start_spacing(value) -> tuple[tuple[float, float], ...]:
    """`check_lock.start_spacing_s` as pairs of a 1-minute load average and the seconds
    between two starts while the load is under it, the lowest load first."""
    return tuple(sorted((float(load), float(seconds)) for load, seconds in value.items()))


def _check_start_spacing(file, where, value) -> None:
    """The check line's spacing: a table, each key a load average above 0 written as a
    number, named once, and each value the seconds between two starts under it."""
    fix = ('give the seconds between two starts for each 1-minute load average, such as '
           'start_spacing_s = { "10" = 15, "15" = 30 }, or leave it out for none')
    seen: dict[float, str] = {}
    for load, seconds in value.items():
        try:
            found = float(load)
        except ValueError:
            found = math.nan
        if not math.isfinite(found) or found <= 0:
            raise ConfigError(file, where, f"holds {load!r}, not a load average above 0", fix)
        if found in seen:
            raise ConfigError(file, where,
                              f"holds {seen[found]!r} and {load!r}, the same load", fix)
        seen[found] = load
        if (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
                or not math.isfinite(seconds) or seconds < 0):
            raise ConfigError(file, where, f"gives {seconds!r} for {load!r}, not a number "
                              "of seconds of at least 0", fix)


def _check_load_wait(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 0",
                          "give the seconds a run may wait in the check line before the "
                          "first in line may start whatever the load, or 0 for never")


def _check_start_free(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 0",
                          "give the free memory, in MiB, the machine must have before "
                          "any check starts, or 0 to read none")


def _check_hold_spacing(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 0",
                          "give the most seconds a moxi rounds line --hold run waits "
                          "after the last start, or 0 for what start_spacing_s gives")


def _check_between_checks(file, where, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 0",
                          "give the seconds after a whole check ends in which other runs "
                          "may start ahead of a waiting one, or 0 for none")


#: The most seconds `check_lock.pass_max_s` may say: a day.
_PASS_MAX_S = 86400


def _check_pass_max(file, where, value) -> None:
    if (isinstance(value, bool) or not isinstance(value, int)
            or not 0 <= value <= _PASS_MAX_S):
        raise ConfigError(file, where, f"is {value!r}, not a whole number from 0 to "
                          f"{_PASS_MAX_S}",
                          "give the seconds a run may wait before no check passes it, "
                          "or 0 for no bound")


def _check_stall_notice(file, where, value) -> None:
    if (isinstance(value, bool) or not isinstance(value, int)
            or not STALL_NOTICE_MINUTES[0] <= value <= STALL_NOTICE_MINUTES[1]):
        low, high = STALL_NOTICE_MINUTES
        raise ConfigError(file, where,
                          f"is {value!r}, not a whole number from {low} to {high}",
                          "give the minutes a check may wait in the check line before "
                          f"its round's lead is told, {low} to {high}")


def _check_memory_mib(file, where, value) -> None:
    """A check's `memory_mib`: 1.2 times the most memory one run of its command holds,
    rounded up to the next 256 MiB, as a whole number of MiB at least
    `MEMORY_MIB_MIN`."""
    if isinstance(value, bool) or not isinstance(value, int) or value < MEMORY_MIB_MIN:
        raise ConfigError(file, where,
                          f"is {value!r}, not a whole number of at least {MEMORY_MIB_MIN}",
                          "give memory_mib: 1.2 x the most memory one run holds, in MiB "
                          "(the MemoryMax its cap enforces), or leave it out to run the "
                          "command only alone")


def _check_workers(file, where, value) -> None:
    """A check's `workers`: how many test workers one run of its command uses, a whole
    number of at least 1."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 1",
                          "give how many test workers one run of the command uses, as "
                          "{workers} fills it in the command, or leave it out")


def _check_scope_memory(file, where, value, key: str) -> None:
    """One of a project check's scope memory figures (`SCOPE_MEMORY_KEYS`): a whole
    number of MiB of at least 1."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(file, where, f"is {value!r}, not a whole number of at least 1",
                          "give the figure in MiB, as {" + key + "} fills it in the "
                          "command, or leave it out")


def _check_required_memory(settings) -> None:
    """Where the core requires caps, every configured local check has its MemoryMax.
    The project's lane tables fall back to its check's figure, so they need no second
    figure. Only `check_text` runs this, not `load`: a missing figure refuses the check
    that would run without it (`checking.check_cap`), not every rounds command. A core
    file that can't give its policy is left to the core's own check, which names it."""
    from moxi import config, proc

    try:
        required = proc.cap_policy().required
    except config.ConfigError:
        return
    if not required:
        return
    for name, project in settings["projects"].items():
        tables = [("check", project.get("check"))]
        ci = project.get("ci")
        if isinstance(ci, dict) and ci.get("local") != "none":
            tables.append(("ci.local", ci.get("local")))
        for label, table in tables:
            if isinstance(table, dict) and "memory_mib" not in table:
                raise ConfigError(
                    settings.file, f"projects.{name}.{label}.memory_mib",
                    "is missing while memory_cap.required is true",
                    "give memory_mib: 1.2 x the most memory one run holds")


def check_cap_policy(env=None):
    """The core's cap policy (`moxi.proc.cap_policy`) as a check's cap reads it. A
    figure the core refuses that a check's cap doesn't read, such as
    `memory_cap.static_max_mib` below 0, leaves the check reading only
    `memory_cap.required` and `memory_cap.checks`; the doctor names the bad figure.
    Any other `ConfigError` is raised."""
    from moxi import config, proc

    try:
        return proc.cap_policy(env)
    except ConfigError as exc:
        if exc.key is None or not exc.key.startswith("memory_cap.") \
                or exc.key in _CHECK_POLICY_KEYS:
            raise
    read = config.load("moxi", Schema.from_resource("moxi", "settings.toml"), env=env)
    return proc.Policy(required=read["memory_cap.required"],
                       checks=read["memory_cap.checks"])


_core_schema: list = []


def core_pressure_max(env=None) -> float:
    """The core memory gate's pressure figure, `memory_gate.psi_some_avg60_max` in the
    core's config, as the file gives it now: above it no run starts beside others while
    the check lock's places follow memory (`check_line.Limits.pressure_max`); 0, or
    below, reads no pressure. The file is parsed again only when it changed. Raises
    `ConfigError` when it can't be read."""
    from moxi import config

    if not _core_schema:
        _core_schema.append(Schema.from_resource("moxi", "settings.toml"))
    figure = config.load("moxi", _core_schema[0], env=env)["memory_gate.psi_some_avg60_max"]
    return max(0.0, float(figure))


def _check_lanes(file, value) -> None:
    """Each `[lanes.<name>]`: a table of `LANE_KEYS`, `shared_lock` a path. One that
    still holds a machine's detail (`MOVED_LANE_KEYS`) is refused with `move_fix`."""
    for name, table in value.items():
        where = f"lanes.{name}"
        moved = [key for key in MOVED_LANE_KEYS
                 if isinstance(table, Mapping) and key in table]
        if moved:
            raise ConfigError(file, f"{where}.{moved[0]}",
                              f"holds {_and(moved)}, "
                              + ("a machine's detail" if len(moved) == 1
                                 else "a machine's details")
                              + ", which the machines record keeps", move_fix(name, table))
        _check_table_keys(file, where, table, LANE_KEYS, "lane")
        if "shared_lock" in table and (not isinstance(table["shared_lock"], str)
                                       or not table["shared_lock"].strip()):
            raise ConfigError(file, f"{where}.shared_lock", "is not a path",
                              "give the path, on that machine, of the lock file its "
                              "scheduled work holds, or leave it out")


def move_fix(name: str, table: Mapping, *, windows: bool | None = None,
             installed: bool | None = None) -> str:
    """The commands that move the machine's details a `[lanes.<name>]` `table` holds into
    the machines record, one line each: `moxi install machines` when machines isn't
    installed (`installed`, read now when None); `moxi machines add` with each value as
    its own flag, written for this system's shell (`windows`, this system's when None:
    Windows' quoting there, POSIX quoting elsewhere); then the keys to remove."""
    import shlex
    import subprocess
    import sys

    windows = sys.platform == "win32" if windows is None else windows
    installed = machines_api() is not None if installed is None else installed
    words = ["moxi", "machines", "add", str(name)]
    for key, flag in MOVED_LANE_KEYS.items():
        if key not in table:
            continue
        values = table[key] if key == "ssh" and isinstance(table[key], list) else [table[key]]
        for value in values:
            given = _flag_value(value)
            # A word that starts with a dash would read as a flag of its own.
            words += [f"{flag}={given}"] if given.startswith("-") else [flag, given]
    line = subprocess.list2cmdline(words) if windows else shlex.join(words)
    moved = [key for key in MOVED_LANE_KEYS if key in table]
    lines = ([] if installed else ["moxi install machines"]) + [
        line, f"then remove {_and(moved)} from [lanes.{name}]"]
    return "\n".join(lines)


def _flag_value(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _and(words) -> str:
    words = list(words)
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _check_project_lanes(file, where, value) -> None:
    """A project's `lanes`: a table of tables, each named by a machine's name, with
    `PROJECT_LANE_KEYS`. Whether the record holds the machine is read at use, and noted
    by `machine_notes`, never refused here."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          f"write each lane the project uses as a [{where}.<name>] table")
    for name, table in value.items():
        at = f"{where}.{name}"
        _check_table_keys(file, at, table, PROJECT_LANE_KEYS, "project's lane")
        for key in ("command", "scoped"):
            if key in table:
                _check_command_line(file, f"{at}.{key}", table[key])  # noqa: MX7 -- at is a config path
        flows.check_timeout(file, f"{at}.timeout_s", table.get("timeout_s"))  # noqa: MX7 -- at is a config path
        if "memory_mib" in table:
            _check_memory_mib(file, f"{at}.memory_mib", table["memory_mib"])  # noqa: MX7 -- at is a config path
        if "workers" in table:
            _check_workers(file, f"{at}.workers", table["workers"])  # noqa: MX7 -- at is a config path
        if "packages_max" in table:
            _check_packages_max(file, f"{at}.packages_max",  # noqa: MX7 -- at is a config path
                                table["packages_max"],
                                "a build may pick and still go to this lane")
        if "not_packages" in table:
            _check_not_packages(file, f"{at}.not_packages",  # noqa: MX7 -- at is a config path
                                table["not_packages"])
        preflight = table.get("preflight", [])
        if (not isinstance(preflight, list)
                or not all(isinstance(line, str) and line.strip() for line in preflight)):
            raise ConfigError(file, f"{at}.preflight",  # noqa: MX7 -- at is a config path
                              "is not a list of non-empty strings",
                              'give each command line to run there first as a string, '
                              'such as ["git --version"]')


def _check_disposable(file, where, value) -> None:
    """Refuse a `disposable` entry that is empty, holds a path separator, or would match
    every name: one with no character outside `*`, `?` and bracket expressions."""
    for entry in value:
        if not entry or "/" in entry or "\\" in entry:
            raise ConfigError(file, where, f"holds {entry!r}, which is not a name glob",
                              "give each entry as a glob for one part of a path, such "
                              "as .venv or *.pyc")
        if not _fixed_part(entry):
            raise ConfigError(file, where, f"holds {entry!r}, which matches every name, "
                              "so no ignored file would keep a worktree",
                              "name what may be lost, such as .venv or *.pyc")


def _fixed_part(glob: str) -> bool:
    """Whether `glob` holds a character outside `*`, `?` and bracket expressions, read
    as `fnmatch` reads them."""
    at = 0
    while at < len(glob):
        char = glob[at]
        if char in "*?":
            at += 1
            continue
        if char == "[":
            end = at + 1
            if end < len(glob) and glob[end] == "!":
                end += 1
            if end < len(glob) and glob[end] == "]":
                end += 1
            end = glob.find("]", end)
            if end != -1:
                at = end + 1
                continue
        return True
    return False


def _check_dir(file, where, project, value) -> None:
    import os

    if not isinstance(value, str) or not value:
        raise ConfigError(file, where, "is not a folder",
                          "give the rounds folder as a string")
    if os.path.isabs(os.path.expanduser(value)):
        return
    if has_notes_dir(project) is False:
        raise ConfigError(
            file, where,
            f"is the relative path {value!r}, and the project {project!r} has no notes "
            "folder to place it in",
            "give an absolute folder, or give the project a notes folder with `moxi "
            f"projects set {project} --notes-root DIR`")


def _check_rounds_dirs_apart(settings) -> None:
    """Refuse two project tables whose `dir` settings reach one folder, once every
    link on the way is followed: a rounds folder belongs to one project. A relative
    `dir` is judged where the project's notes folder is known, and left alone where it
    is not."""
    import os

    from . import folders
    from .errors import RoundsError

    reached: dict[str, str] = {}
    for name, table in settings["projects"].items():
        if "dir" not in table:
            continue
        rounds_dir = os.path.expanduser(table["dir"])
        if not os.path.isabs(rounds_dir):
            try:
                rounds_dir = os.path.join(folders.notes_dir(name), rounds_dir)
            except RoundsError:
                continue
        real = os.path.realpath(rounds_dir)
        first = reached.setdefault(real, name)
        if first != name:
            raise ConfigError(
                settings.file, f"projects.{name}.dir",
                f"is {table['dir']!r}, which is the folder {real}, and "
                f"projects.{first}.dir is that folder too: a rounds folder belongs to "
                "one project",
                f"give {name} or {first} a rounds folder of its own")


def has_notes_dir(project: str) -> bool | None:
    """Whether the project `project` has a notes folder: the one its projects record
    names, else the one the notes module gives it by default. None when that can't be
    told: projects has no such project, or projects or an installed notes can't be
    read."""
    from . import folders
    from .errors import NoFolder, RoundsError

    try:
        folders.notes_dir(project)
    except NoFolder as exc:
        return False if exc.known else None
    except RoundsError:
        return None
    return True


def _check_string(file, where, value, what: str = "a name", *,
                  needed: bool = False) -> None:
    """A key that holds a name: `what` says which, and `needed` that the key can't be
    left out."""
    fix = f"give {what}" if needed else f"give {what}, or leave the key out"
    if value is None:
        raise ConfigError(file, where, "is missing", fix)
    if not isinstance(value, str):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a name", fix)
    if not value:
        raise ConfigError(file, where, "is empty", fix)


def _check_bool(file, where, value) -> None:
    if not isinstance(value, bool):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a boolean",
                          "give true or false")


def _check_role_brief(file, where, value) -> None:
    """A `role_brief` table: a list of strings for each of the roles it names, one of
    `BRIEF_ROLES`."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          "give a table of roles, as role_brief = { build = [\"...\"] }")
    for role, lines in value.items():
        if role not in BRIEF_ROLES:
            raise ConfigError(file, f"{where}.{role}", "is not a role a brief is written for",
                              "use one of " + ", ".join(BRIEF_ROLES))
        _check_strings(file, f"{where}.{role}", lines)


def _check_strings(file, where, value) -> None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(file, where, "is not a list of strings",
                          "give each item as a string")


def _check_globs(file, where, value, *,
                        every: str = "so the drift gate would read none") -> None:
    """Refuse a value that is not a list of path globs relative to the repo's root,
    written with `/`: an entry that is empty, holds a backslash, starts with `/` or `./`,
    or has no character besides `/` outside `*`, `?` and bracket expressions, which would
    match every path (`every` says what that would do). The legacy `drift_ignore`,
    `bookkeeping.paths`, `generated_files.paths`, `settled_files.paths` and a render
    table's paths are held to these rules."""
    _check_strings(file, where, value)
    for entry in value:
        if not entry:
            problem = "which is empty"
        elif "\\" in entry:
            problem = "which holds a \\"
        elif entry.startswith(("/", "./")):
            problem = "which is not relative to the repo's root"
        elif not _fixed_part(entry.replace("/", "")):
            problem = f"which matches every path, {every}"
        else:
            continue
        raise ConfigError(file, where, f"holds {entry!r}, {problem}",
                          "write paths relative to the repo's root, with /, such as "
                          "docs/ledger.tsv or *.tsv")


def _check_generated_files(file, where, value) -> None:
    """Refuse a `generated_files` value `_check_path_commands` refuses."""
    _check_path_commands(
        file, where, value, key="generated_files",
        example='generated_files = { paths = ["build/*"], commands = ["make build"], '
                "timeout_s = 300 }",
        paths_what="the globs of the paths the commands write",
        commands_what="the command lines that remake them",
        every="so every conflict would read as generated")


def _check_settled_files(file, where, value) -> None:
    """Refuse a `settled_files` value `_check_path_commands` refuses."""
    _check_path_commands(
        file, where, value, key="settled_files",
        example='settled_files = { paths = ["CHANGELOG.md"], commands = '
                '["python tools/settle.py {target} {tip}"], timeout_s = 60 }',
        paths_what="the globs of the paths the commands settle",
        commands_what="the command lines that settle them",
        every="so the commands would run at every merge and could write any file")


def _check_path_commands(file, where, value, *, key: str, example: str, paths_what: str,
                         commands_what: str, every: str) -> None:
    """Refuse a value of the setting `key` that is not a table of `paths`, a non-empty
    list of path globs held to `_check_globs`'s rules, `commands`, a non-empty list of
    command lines that each split into a command, and an optional `timeout_s`."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          f"write it as {example}")
    for other in value:
        if other not in GENERATED_KEYS:
            raise ConfigError(file, f"{where}.{other}", f"is not a key of {key}",
                              f"remove it; {key} takes "
                              + ", ".join(f"`{one}`" for one in GENERATED_KEYS))
    for name, what in (("paths", paths_what), ("commands", commands_what)):
        found = value.get(name)
        if not isinstance(found, list) or not found:
            raise ConfigError(file, f"{where}.{name}",
                              "is missing" if found is None else "is not a non-empty list",
                              f"give {what} as a list with at least one item: {example}")
    _check_globs(file, f"{where}.paths", value["paths"], every=every)
    for command in value["commands"]:
        if not isinstance(command, str) or not command.strip():
            raise ConfigError(file, f"{where}.commands",
                              f"holds {command!r}, which is not a command line",
                              "give each command as one non-empty string, such as "
                              '"make build"')
        _check_command_line(file, f"{where}.commands", command)
    flows.check_timeout(file, f"{where}.timeout_s", value.get("timeout_s"))


def _check_bookkeeping(file, where, value) -> None:
    """Refuse a `bookkeeping` value that is not a table of `paths`, a list of path globs
    held to `_check_globs`'s rules, `version_only`, a list of repo-relative paths held to
    the same rules, and `checked_lockfiles`, a list of names of `drift.LOCKFILES`; each
    key may be left out."""
    from . import bookkeeping, drift

    example = ('bookkeeping = { paths = ["packages/*/CHANGELOG.md"], '
               'version_only = ["uv.lock"], checked_lockfiles = ["uv.lock"] }')
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          f"write it as {example}")
    for other in value:
        if other not in bookkeeping.KEYS:
            raise ConfigError(file, f"{where}.{other}", "is not a key of bookkeeping",
                              "remove it; bookkeeping takes "
                              + ", ".join(f"`{key}`" for key in bookkeeping.KEYS))
    for key in ("paths", "version_only"):
        if key in value:
            _check_globs(file, f"{where}.{key}", value[key],
                                every="so every change would read as bookkeeping")
    if "checked_lockfiles" in value:
        found = value["checked_lockfiles"]
        _check_strings(file, f"{where}.checked_lockfiles", found)
        for name in found:
            if name not in drift.LOCKFILES:
                raise ConfigError(
                    file, f"{where}.checked_lockfiles",
                    f"holds {name!r}, which is not a lockfile rounds knows",
                    "name only lockfiles the project's check enforces, each one of "
                    + ", ".join(drift.LOCKFILES))


def _check_private_files(file, where, value) -> None:
    """Refuse a `private_files` value that is not a list of literal paths, each relative
    to the project's root, written with `/`, and named once. Whether a file is there,
    tracked or ignored is the repo's state, read by `commission` and the doctor."""
    _check_strings(file, where, value)
    seen = set()
    for entry in value:
        problem = _private_file_problem(entry)
        if problem:
            raise ConfigError(file, where, f"holds {entry!r}, {problem}",
                              "give each private file as a path relative to the "
                              "project's root, with / between its parts, such as "
                              "AGENTS.md or notes/local.md")
        if entry in seen:
            raise ConfigError(file, where, f"holds {entry!r} twice",
                              "give each private file once")
        seen.add(entry)


def _private_file_problem(entry: str) -> str:
    """What makes `entry` no literal relative path to a file, or "" when nothing does."""
    if not entry:
        return "which is empty"
    if any(ord(char) < 32 or ord(char) == 127 for char in entry):
        return "which holds a control character"
    if "\\" in entry:
        return "which holds a \\; write / between the parts"
    if entry.startswith(("/", "~")) or (len(entry) > 1 and entry[1] == ":"):
        return "which is not relative to the project's root"
    if any(char in entry for char in "*?["):
        return "which holds *, ? or [; each entry is a literal path, not a glob"
    if entry.startswith(":"):
        return "which starts with :, which git reads as pathspec magic"
    parts = entry.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return "which has an empty, . or .. part"
    if any(part.casefold() == ".git" for part in parts):
        return "which has a .git part"
    return ""


def _check_check(file, where, value, *,
                 keys=("alone", "command", "timeout_s", "memory_mib", "workers")) -> None:
    """The repo's check: a command line that splits into a command, its time limit, the
    most memory one run holds (`memory_mib`, which `{memory_mib}` in the command line is
    filled with), how many test workers one run uses (`workers`, which fills
    `{workers}`), and whether a run must have the check lock to itself (`alone`, a
    bool). The project's own check also takes `scoped`, the command line
    a queue project's build is checked by, `{base}` in it filled in at each run
    (`_check_project_check`); `ci.local` takes the others alone."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          'write it as { command = "make check", timeout_s = 600 }')
    for other in value:
        if other not in keys:
            raise ConfigError(file, f"{where}.{other}", "is not a key of a check",
                              "remove it; a check takes "
                              + ", ".join(f"`{key}`" for key in keys))
    _check_command_line(file, f"{where}.command", value.get("command"))
    if "scoped" in value:
        _check_command_line(file, f"{where}.scoped", value["scoped"])
    flows.check_timeout(file, f"{where}.timeout_s", value.get("timeout_s"))
    if "memory_mib" in value:
        _check_memory_mib(file, f"{where}.memory_mib", value["memory_mib"])
    if "workers" in value:
        _check_workers(file, f"{where}.workers", value["workers"])
    if "alone" in value and not isinstance(value["alone"], bool):
        raise ConfigError(file, f"{where}.alone", f"is {value['alone']!r}, not true or false",
                          "give true where a run must have the check lock to itself, or "
                          "leave it out")


#: The keys of a project's own check table.
PROJECT_CHECK_KEYS = (
    "alone",
    "command",
    "memory_high_mib",
    "memory_max_mib",
    "memory_mib",
    "pick",
    "precheck",
    "precheck_before_verdict",
    "precheck_from",
    "precheck_run",
    "precheck_timeout_s",
    "precheck_workers",
    "scoped",
    "settings",
    "skip_passed",
    "timeout_s",
    "wait_for_verdict",
    "workers",
)
#: The keys of a project's check table that turn the pre-check and its gate on, which
#: come together: the gate's command, the part's and the settings command.
PRECHECK_KEYS = ("precheck", "precheck_run", "settings")


def _check_project_check(file, where, value) -> None:
    """The project's own check: a check (`_check_check`) that may also name `scoped`, a
    scoped check's `pick`, and the pre-check's command lines, `precheck`, `precheck_run`
    and `settings`, which come together, with `precheck_from`, the commit of the repo
    the pre-check applies from, `precheck_timeout_s`, the limit on the gate's and
    the settings command, `memory_high_mib` and `memory_max_mib`, the memory figures of
    the scope the commands run their tests in, which fill their placeholders in the
    command lines, `skip_passed`, a bool that hands a check the build's line
    passes, `precheck_before_verdict`, globs over the ids of the parts that run before
    the build's verdict, and `precheck_workers`, the test workers one part uses, which
    need them. `wait_for_verdict`, a bool, needs no pre-check."""
    _check_check(file, where, value, keys=PROJECT_CHECK_KEYS)
    for key in SCOPE_MEMORY_KEYS:
        if key in value:
            _check_scope_memory(file, f"{where}.{key}", value[key], key)
    if all(_whole(value, key) is not None for key in SCOPE_MEMORY_KEYS) and (
            value["memory_max_mib"] < value["memory_high_mib"]):
        raise ConfigError(file, f"{where}.memory_max_mib",
                          f"is {value['memory_max_mib']}, under memory_high_mib "
                          f"({value['memory_high_mib']})",
                          "give a memory_max_mib of at least memory_high_mib")
    if "pick" in value:
        _check_reach(file, f"{where}.pick", value["pick"], name="pick",
                     extra=(PICK_DIR_KEY,))
        pick = value["pick"]
        if isinstance(pick, dict) and PICK_DIR_KEY in pick:
            _check_pick_dir(file, f"{where}.pick.{PICK_DIR_KEY}", pick[PICK_DIR_KEY])
    for key in PRECHECK_KEYS:
        if key in value:
            _check_command_line(file, f"{where}.{key}", value[key])
    named = [key for key in PRECHECK_KEYS if key in value]
    if named and len(named) != len(PRECHECK_KEYS):
        missing = next(key for key in PRECHECK_KEYS if key not in value)
        raise ConfigError(file, f"{where}.{missing}",
                          f"is missing, and {named[0]} needs it",
                          "the pre-check's precheck, precheck_run and settings come "
                          "together: name all three, or none")
    if "precheck_timeout_s" in value:
        flows.check_timeout(file, f"{where}.precheck_timeout_s",
                            value["precheck_timeout_s"])
        if not named:
            raise ConfigError(file, f"{where}.precheck_timeout_s",
                              "sets a limit for a pre-check the table doesn't run",
                              "name precheck, precheck_run and settings too, or remove "
                              "it")
    if "skip_passed" in value:
        if not isinstance(value["skip_passed"], bool):
            raise ConfigError(file, f"{where}.skip_passed",
                              f"is {flows.kind_of(value['skip_passed'])}, not true or false",
                              "write skip_passed = true, or remove it")
        if not named:
            raise ConfigError(file, f"{where}.skip_passed",
                              "hands on passes recorded under the settings fingerprint, "
                              "which the table doesn't read",
                              "name precheck, precheck_run and settings too, or remove "
                              "it")
    if "wait_for_verdict" in value and not isinstance(value["wait_for_verdict"], bool):
        raise ConfigError(file, f"{where}.wait_for_verdict",
                          f"is {flows.kind_of(value['wait_for_verdict'])}, not true or false",
                          "write wait_for_verdict = true, or remove it")
    if "precheck_before_verdict" in value:
        _check_strings(file, f"{where}.precheck_before_verdict",
                       value["precheck_before_verdict"])
        if not all(value["precheck_before_verdict"]):
            raise ConfigError(file, f"{where}.precheck_before_verdict",
                              "holds an empty string, which names no part",
                              "give each part's id, or a glob over them such as static:*")
        if not named:
            raise ConfigError(file, f"{where}.precheck_before_verdict",
                              "names parts of a pre-check the table doesn't run",
                              "name precheck, precheck_run and settings too, or remove "
                              "it")
    if "precheck_workers" in value:
        _check_workers(file, f"{where}.precheck_workers", value["precheck_workers"])
        if not named:
            raise ConfigError(file, f"{where}.precheck_workers",
                              "gives the workers of a pre-check the table doesn't run",
                              "name precheck, precheck_run and settings too, or remove "
                              "it")
    if "precheck_from" in value:
        commit = value["precheck_from"]
        if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ConfigError(file, f"{where}.precheck_from",
                              f"is {commit!r}, not a commit written as 40 hex digits",
                              "give the whole id of the commit the pre-check applies "
                              "from, as git rev-parse prints it")
        if not named:
            raise ConfigError(file, f"{where}.precheck_from",
                              "names a commit for a pre-check the table doesn't run",
                              "name precheck, precheck_run and settings too, or "
                              "remove it")


def _check_command_line(file, where, command) -> None:
    """A check's command line: one string that splits into a command."""
    import shlex

    if not isinstance(command, str):
        raise ConfigError(file, where,
                          "is missing" if command is None else "is not a command line",
                          "give the check's command line as one string")
    try:
        words = shlex.split(command)
    except ValueError as exc:
        raise ConfigError(file, where,
                          f"does not split into a command and its arguments ({exc})",
                          "close every quote, as you would in a shell") from None
    if not words:
        raise ConfigError(file, where, "splits into no command",
                          "name the command to run, or remove `check`")


#: A checklist item's id: lower-case words of letters and digits joined by `-`.
_ITEM_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
#: The longest checklist item id.
_ITEM_ID_CHARS = 32
#: A skill's name as a harness lists it, optionally `<plugin>:<skill>`.
_SKILL_PART = r"[A-Za-z0-9][A-Za-z0-9._-]*"
_SKILL = re.compile(rf"{_SKILL_PART}(:{_SKILL_PART})?")
#: The keys of a checklist item, and of a watched-paths entry (`only_new` may be left out).
_ITEM_KEYS = ("id", "text", "skills")
_WATCH_KEYS = ("pattern", "note", "skills", "only_new")


def _check_line(file, where, value, what: str) -> None:
    """One line of plain text, not empty."""
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise ConfigError(file, where,
                          "is missing" if value is None else "is not one line of text",
                          f"give {what} as one line of plain language")


def _check_skills(file, where, value) -> None:
    """A list of at least one skill name, each named once and as a harness lists it."""
    if not isinstance(value, list) or not value:
        raise ConfigError(file, where,
                          "is missing" if value is None else "is not a list of skill names",
                          'name at least one skill to load: skills = ["layout-review"]')
    seen = set()
    for name in value:
        if not isinstance(name, str) or not _SKILL.fullmatch(name):
            raise ConfigError(file, where, f"holds {name!r}, which is not a skill's name",
                              "name the skill as the harness lists it, as layout-review")
        if name in seen:
            raise ConfigError(file, where, f"names {name!r} twice",
                              "name each skill once")
        seen.add(name)


def _check_table_keys(file, where, entry, keys, what: str) -> None:
    if not isinstance(entry, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(entry)}, not a table",
                          f"write each {what} as a table of " + ", ".join(keys))
    for other in entry:
        if other not in keys:
            raise ConfigError(file, f"{where}.{other}", f"is not a key of a {what}",
                              f"remove it; a {what} takes " + ", ".join(keys))


def _check_checklist(file, where, value) -> None:
    """The project's checklist: a list of items, each `id`, `text` and `skills`, every id
    used once."""
    if not isinstance(value, list):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a list",
                          'write it as a list of items: [ { id = "public-surface", text = '
                          '"...", skills = ["layout-review"] } ]')
    seen = set()
    for index, item in enumerate(value):
        here = f"{where}[{index}]"
        _check_table_keys(file, here, item, _ITEM_KEYS, "checklist item")
        item_id = item.get("id")
        if (not isinstance(item_id, str) or len(item_id) > _ITEM_ID_CHARS
                or not _ITEM_ID.fullmatch(item_id)):
            raise ConfigError(file, f"{here}.id",
                              "is missing" if item_id is None
                              else f"is {item_id!r}, which is not an item id",
                              f"give lower-case words of letters and digits joined by -, "
                              f"at most {_ITEM_ID_CHARS} characters, as public-surface")
        if item_id in seen:
            raise ConfigError(file, f"{here}.id", f"is {item_id!r}, an id used before",
                              "give each item an id of its own")
        seen.add(item_id)
        _check_line(file, f"{here}.text", item.get("text"), "the item")
        _check_skills(file, f"{here}.skills", item.get("skills"))


def _check_watched_paths(file, where, value) -> None:
    """The project's watched paths: a list of entries, each `pattern`, `note`, `skills`
    and optionally `only_new`."""
    if not isinstance(value, list):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a list",
                          'write it as a list of entries: [ { pattern = "packages/*/", '
                          'note = "...", skills = ["layout-review"] } ]')
    for index, entry in enumerate(value):
        here = f"{where}[{index}]"
        _check_table_keys(file, here, entry, _WATCH_KEYS, "watched-paths entry")
        pattern = entry.get("pattern")
        problem = _pattern_problem(pattern)
        if problem:
            raise ConfigError(file, f"{here}.pattern",
                              "is missing" if pattern is None else f"is {pattern!r}, {problem}",
                              "write / between parts; it matches a path written with \\ too"
                              if isinstance(pattern, str) and "\\" in pattern else
                              "give a path relative to the project's root, with / between "
                              "its parts and a / at the end for a folder, as packages/*/")
        _check_line(file, f"{here}.note", entry.get("note"), "the note")
        _check_skills(file, f"{here}.skills", entry.get("skills"))
        if "only_new" in entry:
            _check_bool(file, f"{here}.only_new", entry["only_new"])


def _pattern_problem(pattern) -> str:
    """What makes `pattern` no watched-paths pattern, or "" when nothing does. One `/` at
    its end is the folder mark, taken off before its parts are read; every other `/`
    stands between two parts that are not empty."""
    if not isinstance(pattern, str) or not pattern:
        return "which is empty"
    if any(ord(char) < 32 or ord(char) == 127 for char in pattern):
        return "which holds a control character"
    if "\\" in pattern:
        return "which holds a \\"
    if pattern.startswith("/"):
        return "which is not relative to the project's root"
    body = pattern[:-1] if pattern.endswith("/") else pattern
    parts = body.split("/")
    if re.match(r"[A-Za-z]:", parts[0]):
        return "which names a drive"
    if any(part == "" for part in parts):
        return "which has an empty part"
    if any(part in (".", "..") for part in parts):
        return "which has a . or .. part"
    for part in parts:
        if "**" in part and part != "**":
            return "which holds ** inside a part; ** stands alone, as a whole part"
        if _unclosed(part):
            return "which holds a [ with no closing ]"
    return ""


def _unclosed(part: str) -> bool:
    """Whether `part` holds a `[` with no `]` closing it, read as `fnmatch` reads one."""
    at = part.find("[")
    while at != -1:
        end = at + 1
        if end < len(part) and part[end] == "!":
            end += 1
        if end < len(part) and part[end] == "]":
            end += 1
        end = part.find("]", end)
        if end == -1:
            return True
        at = part.find("[", end + 1)
    return False


#: The keys of `ci`.
_CI_KEYS = (
    "build_workflows",
    "cancel_landed_runs",
    "full_ref",
    "ids",
    "jobs",
    "local",
    "move",
    "reach",
    "ref",
    "remote",
    "retest",
    "status",
    "status_timeout_s",
    "systems",
    "systems_reference",
    "workflows",
)
#: The keys of ``ci.move``.
_MOVE_KEYS = ("after_s", "jobs", "label", "route", "slots", "to", "unroute")
#: The keys of `ci.reach`.
_REACH_KEYS = ("command", "timeout_s")
#: The keys of `ci.retest`.
_RETEST_KEYS = (
    "command",
    "jobs",
    "memory_mib",
    "timeout_s",
    "workers",
)
#: How long a `reach` command may run when its table leaves `timeout_s` out, in seconds.
REACH_TIMEOUT_S = 300
#: The keys of a `ci.workflows` entry written as a table.
_WORKFLOW_KEYS = ("path", "jobs", "matrix", "pick", "reads_candidates", "stands_for")


def _check_ci(file, where, value) -> None:
    """CI in place of the full check: the workflow files, each read whole or by the jobs
    it names, the local part, where the tip is pushed, the second template of CI's own
    refs, the commands that read a commit's runs and a run's jobs, and the full run's
    jobs of each target system with the branch of the target's reference run."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          'write it as { workflows = [".github/workflows/ci.yml"], '
                          'local = "none" }')
    for other in value:
        if other not in _CI_KEYS:
            raise ConfigError(file, f"{where}.{other}", "is not a key of ci",
                              "remove it; ci takes " + ", ".join(_CI_KEYS))
    workflows = value.get("workflows")
    if not isinstance(workflows, list) or not workflows:
        raise ConfigError(file, f"{where}.workflows",
                          "is missing" if workflows is None else "names no workflow",
                          "name each workflow by its file's path in the repo: "
                          'workflows = [".github/workflows/ci.yml"]')
    for entry in workflows:
        _check_workflow(file, f"{where}.workflows", entry)
    if "build_workflows" in value:
        _check_build_workflows(file, f"{where}.build_workflows", value["build_workflows"])
    if all(isinstance(entry, dict) and entry.get("reads_candidates") is True
           for entry in workflows):
        raise ConfigError(file, f"{where}.workflows",
                          "marks every workflow reads_candidates, so none reads a full run",
                          "name the full run's workflow too, with no reads_candidates key")
    if "cancel_landed_runs" in value:
        cancel_key = f"{where}.cancel_landed_runs"
        _check_bool(file, cancel_key, value["cancel_landed_runs"])
        if value["cancel_landed_runs"] and not any(
                isinstance(entry, dict) and entry.get("reads_candidates") is True
                for entry in workflows):
            raise ConfigError(file, cancel_key,
                              "needs a workflow marked reads_candidates",
                              "mark a separate candidate workflow reads_candidates = true, "
                              "or set cancel_landed_runs = false")
    local = value.get("local")
    if local is None:
        raise ConfigError(file, f"{where}.local", "is missing",
                          'declare the short local run of what CI can\'t do: local = '
                          '{ command = "...", timeout_s = N }, or local = "none" where '
                          "CI does all of it")
    if local != "none":
        if not isinstance(local, dict):
            raise ConfigError(file, f"{where}.local",
                              f"is {local!r}, neither a command table nor \"none\"",
                              'write local = { command = "...", timeout_s = N } or '
                              'local = "none"')
        _check_check(file, f"{where}.local", local)
    if "remote" in value:
        _check_string(file, f"{where}.remote", value["remote"], "a remote's name")
    if "ref" in value:
        _check_ref(file, f"{where}.ref", value["ref"])
        if "remote" not in value:
            raise ConfigError(file, f"{where}.ref", "is set with no remote to push it to",
                              f'set {where}.remote too: remote = "origin"')
    if "full_ref" in value:
        _check_full_ref(file, f"{where}.full_ref", value["full_ref"], value.get("ref"),
                        where=where)
    _check_systems_keys(file, where, value)
    for key in ("status", "ids", "jobs"):
        if key in value:
            flows.check_argv(file, f"{where}.{key}", value[key])
    flows.check_timeout(file, f"{where}.status_timeout_s", value.get("status_timeout_s"))
    if "reach" in value:
        _check_reach(file, f"{where}.reach", value["reach"], ignore=True)
    if "retest" in value:
        _check_retest(file, f"{where}.retest", value["retest"])
    if "move" in value:
        _check_move(file, f"{where}.move", value["move"])


def _check_move(file, where, value) -> None:
    """``ci.move``: the jobs and labels of a bounded, reversible runner move."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          'write it as { jobs = ["browser *"], label = "hosted", '
                          'slots = 5, after_s = 1200, to = "other", '
                          'route = ["route"], unroute = ["unroute"] }')
    for other in value:
        if other not in _MOVE_KEYS:
            raise ConfigError(file, f"{where}.{other}", "is not a key of move",
                              "remove it; move takes " + ", ".join(_MOVE_KEYS))
    jobs = value.get("jobs")
    why = _names_problem(jobs)
    if why is not None:
        raise ConfigError(file, f"{where}.jobs", why,
                          'name each movable job or pattern once: jobs = ["browser *"]')
    for key in ("label", "to"):
        found = value.get(key)
        if not isinstance(found, str) or not found.strip():
            raise ConfigError(file, f"{where}.{key}",
                              "is missing" if found is None else "is not a non-empty string",
                              f'name the runner label as {key} = "label"')
    slots = value.get("slots")
    if isinstance(slots, bool) or not isinstance(slots, int) or slots < 1:
        raise ConfigError(file, f"{where}.slots",
                          f"is {slots!r}, not a whole number of at least 1",
                          "give the count that means the label is full, as slots = 5")
    after_s = value.get("after_s")
    if (isinstance(after_s, bool) or not isinstance(after_s, (int, float))
            or after_s <= 0):
        raise ConfigError(file, f"{where}.after_s",
                          f"is {after_s!r}, not a number of seconds above 0",
                          "give the wait before a move, as after_s = 1200")
    for key in ("route", "unroute"):
        command = value.get(key)
        if (not isinstance(command, list) or not command
                or not all(isinstance(word, str) and word for word in command)):
            other = "unroute" if key == "route" else "route"
            raise ConfigError(file, f"{where}.{key}",
                              "is missing" if command is None else "is not an argument list",
                              f"give both commands as argument lists: {key} = [\"tool\", "
                              f'"{key}\"], {other} = [\"tool\", \"{other}\"]')


def _check_systems_keys(file, where, value: dict) -> None:
    """`ci.systems` and `ci.systems_reference`: each set only with the other, and
    `systems` only beside `full_ref`, whose prefix the read finds a proof run by."""
    from . import ci

    if "systems" in value:
        _check_systems(file, f"{where}.systems", value["systems"])
        for key, example in (("full_ref", 'full_ref = "ci-full/{branch}"'),
                             ("systems_reference", 'systems_reference = "main"')):
            if key not in value:
                raise ConfigError(file, f"{where}.systems", f"is set with no {key} beside it",
                                  f"set {where}.{key} too: {example}")
    if "systems_reference" in value:
        reference = value["systems_reference"]
        _check_string(file, f"{where}.systems_reference", reference, "a branch's name")
        why = ci.branch_problem(reference)
        if why is not None:
            raise ConfigError(file, f"{where}.systems_reference", why,
                              'give the branch whose full run is the target\'s reference: '
                              'systems_reference = "main"')
        if "systems" not in value:
            raise ConfigError(file, f"{where}.systems_reference",
                              "is set with no systems beside it",
                              f"set {where}.systems too, the full run's jobs of each "
                              'system: systems = { macos = ["test (macos-latest)"] }, or '
                              "remove systems_reference")


def _check_systems(file, where, value) -> None:
    """`ci.systems`: for each system of `SYSTEMS`, a non-empty list of the full run's
    job names or patterns that test it, each given once."""
    example = 'systems = { macos = ["test (macos-latest)"], windows = ["test (windows-*)"] }'
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          f"write it as {example}")
    for system, jobs in value.items():
        if system not in SYSTEMS:
            raise ConfigError(file, f"{where}.{system}", "is not a system a stage may target",
                              f"use {' or '.join(SYSTEMS)}")
        if (not isinstance(jobs, list) or not jobs
                or not all(isinstance(one, str) and one for one in jobs)):
            raise ConfigError(file, f"{where}.{system}",
                              "is not a non-empty list of non-empty strings",
                              "name each job of the full run that tests the system, by "
                              "its name or a pattern with * for any text: "
                              f'{system} = ["test ({system}-latest)"]')
        twice = next((one for index, one in enumerate(jobs) if one in jobs[:index]), None)
        if twice is not None:
            raise ConfigError(file, f"{where}.{system}", f"gives {twice!r} twice",
                              "give each job name or pattern once")


def _check_retest(file, where, value) -> None:
    """`ci.retest`: a bounded command with standalone `{tests}` and a JUnit report."""
    import shlex

    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          'write it as { command = "tool {tests} --junit {report}", '
                          'timeout_s = 600 }')
    for other in value:
        if other not in _RETEST_KEYS:
            raise ConfigError(file, f"{where}.{other}", "is not a key of retest",
                              "remove it; retest takes " + ", ".join(_RETEST_KEYS))
    command = value.get("command")
    if command is None:
        raise ConfigError(file, f"{where}.command", "is missing",
                          "give the command as one string with {tests} and {report}")
    if not isinstance(command, str):
        raise ConfigError(file, f"{where}.command", "is not a string",
                          "give the command as one string")
    try:
        words = shlex.split(command)
    except ValueError as exc:
        raise ConfigError(file, f"{where}.command",
                          f"does not split into words ({exc})",
                          "close every quote, as you would in a shell") from None
    if not words:
        raise ConfigError(file, f"{where}.command", "splits into no words",
                          "name the command to run")
    if "{tests}" not in words:
        problem = ("has {tests} inside a longer word" if any("{tests}" in word
                                                              for word in words)
                   else "has no standalone {tests} word")
        raise ConfigError(file, f"{where}.command", problem,
                          "put {tests} by itself, so each test becomes one argument")
    if not any("{report}" in word for word in words):
        raise ConfigError(file, f"{where}.command", "has no {report}",
                          "give the command the JUnit report path as {report}")
    timeout_s = value.get("timeout_s")
    if timeout_s is None:
        raise ConfigError(file, f"{where}.timeout_s", "is missing",
                          "give how long one run may take, in seconds: timeout_s = 600")
    if (isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float))
            or timeout_s <= 0):
        raise ConfigError(file, f"{where}.timeout_s",
                          "is not a number of seconds above 0",
                          "give how long one run may take, in seconds: timeout_s = 600")
    if "memory_mib" in value:
        _check_memory_mib(file, f"{where}.memory_mib", value["memory_mib"])
    if "workers" in value:
        _check_workers(file, f"{where}.workers", value["workers"])
    if "jobs" in value and (not isinstance(value["jobs"], list)
                            or not all(isinstance(one, str) and one.strip()
                                       for one in value["jobs"])):
        raise ConfigError(file, f"{where}.jobs",
                          "is not a list of non-empty job name patterns",
                          'give job names or patterns, as jobs = ["scoped", "browser *"]')


def _check_reach(file, where, value, *, name="reach", extra=(), ignore=False) -> None:
    """A package-list command: the command that names packages, how long it may run,
    and the keys its caller adds. `name` is the table's key, as a refusal names it;
    `ignore` takes `{ignore}` in the command, as a whole word only."""
    if not isinstance(value, dict):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a table",
                          'write it as { command = "tool {base}", timeout_s = 300 }')
    keys = tuple(sorted((*_REACH_KEYS, *extra)))
    for other in value:
        if other not in keys:
            shown = [f"`{key}`" for key in keys]
            raise ConfigError(file, f"{where}.{other}", f"is not a key of {name}",
                              f"remove it; {name} takes "
                              + ", ".join(shown[:-1]) + " and " + shown[-1])
    _check_reach_command(file, f"{where}.command", value.get("command"), ignore=ignore)
    if "timeout_s" in value:
        _check_reach_timeout(file, f"{where}.timeout_s", value["timeout_s"])


def _check_pick_dir(file, where, pick_dir) -> None:
    """A folder template for one picked package, relative to the run's root, with
    `{name}` standing for the package name."""
    if not isinstance(pick_dir, str):
        raise ConfigError(file, where, "is not a string",
                          'give a relative folder with `{name}`, as "packages/{name}"')
    if "{name}" not in pick_dir:
        raise ConfigError(file, where, "does not hold `{name}`",
                          'give a relative folder with `{name}`, as "packages/{name}"')
    example = pick_dir.replace("{name}", "package")
    parts = example.split("/")
    if (pick_dir.startswith(("/", "~")) or "\\" in pick_dir
            or (len(pick_dir) > 1 and pick_dir[1] == ":")
            or any(part in ("", ".", "..") for part in parts)):
        raise ConfigError(file, where, "is not a relative folder",
                          'give a folder relative to the run\'s root, as "packages/{name}"')


def _check_reach_command(file, where, command, *, ignore=False) -> None:
    """A reach command: one string that splits into words. `{base}` stays as written.
    With `ignore`, a word that holds `{ignore}` is that word alone."""
    import shlex

    if command is None:
        raise ConfigError(file, where, "is missing",
                          'give the command as one string, as command = "tool {base}"')
    if not isinstance(command, str):
        raise ConfigError(file, where, "is not a string",
                          "give the command as one string")
    try:
        words = shlex.split(command)
    except ValueError as exc:
        raise ConfigError(file, where, f"does not split into words ({exc})",
                          "close every quote, as you would in a shell") from None
    if not words:
        raise ConfigError(file, where, "splits into no words",
                          "name the command to run")
    if ignore and any(IGNORE_FIELD in word and word != IGNORE_FIELD for word in words):
        raise ConfigError(file, where, f"holds {IGNORE_FIELD} inside a word",
                          f"write {IGNORE_FIELD} as a word of its own, as "
                          f'command = "tool --base {{base}} {IGNORE_FIELD}"')


def _check_reach_timeout(file, where, timeout_s) -> None:
    """A reach time limit: a number of seconds above 0. A bool is not one."""
    if (isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float))
            or timeout_s <= 0):
        raise ConfigError(file, where, "is not a number of seconds above 0",
                          "give a number above 0, or leave the key out for 300")


def _names_problem(value) -> str | None:
    """Why `value` is not a list of names, each once; None when it is."""
    if (not isinstance(value, list) or not value
            or not all(isinstance(one, str) and one.strip() for one in value)):
        return "is not a list of job names"
    if len(set(value)) != len(value):
        return "names a job twice"
    return None


def _check_build_workflows(file, where, value) -> None:
    """`ci.build_workflows`: the workflows a queue project's check by CI reads at a
    build's tip, each entry as a `ci.workflows` entry takes it, less `reads_candidates`."""
    if not isinstance(value, list) or not value:
        raise ConfigError(file, where,
                          "names no workflow" if isinstance(value, list)
                          else f"is {flows.kind_of(value)}, not a list",
                          "name each workflow a build's check reads by its file's path in "
                          'the repo: build_workflows = [".github/workflows/check.yml"]')
    for entry in value:
        if isinstance(entry, dict) and "reads_candidates" in entry:
            raise ConfigError(file, f"{where}.reads_candidates",
                              "is set on a workflow a build's check reads, and only a "
                              "ci.workflows entry reads a queue's candidate",
                              "remove it here, or move the entry to ci.workflows")
        _check_workflow(file, where, entry)


def _check_workflow(file, where, entry) -> None:
    """One `ci.workflows` entry: a path inside the repo, or a table of the `path`, the
    `jobs` read of its run by name, the `matrix` patterns of the jobs read by pattern
    (one of the two at least), the `pick` job among `jobs`, `reads_candidates`, true
    for the workflow a queue's candidate is read by, and `stands_for`, a table of job
    names: each job of its run, by its name or by a matrix pattern (`*` for any text),
    to the job of the target's full run it stands for."""
    from pathlib import PurePosixPath

    path = entry
    if isinstance(entry, dict):
        for other in entry:
            if other not in _WORKFLOW_KEYS:
                raise ConfigError(file, f"{where}.{other}",
                                  "is not a key of a workflow entry",
                                  "remove it; an entry takes " + ", ".join(_WORKFLOW_KEYS))
        path = entry.get("path")
        jobs, matrix = entry.get("jobs"), entry.get("matrix")
        if jobs is not None or matrix is None:
            why = "is missing" if jobs is None else _names_problem(jobs)
            if why is not None:
                raise ConfigError(file, f"{where}.jobs", why,
                                  'name each job read once, as its run names it: '
                                  'jobs = ["linux"], or give the entry as its path '
                                  "alone to read the whole run")
        if matrix is not None:
            why = _names_problem(matrix)
            if why is not None:
                raise ConfigError(file, f"{where}.matrix", why.replace("job names",
                                                                       "name patterns"),
                                  "give each pattern once, * for any text in a name: "
                                  'matrix = ["browser (*)"]')
        pick = entry.get("pick")
        if pick is not None and (not isinstance(pick, str) or pick not in (jobs or ())):
            raise ConfigError(file, f"{where}.pick", f"is {pick!r}, which jobs does not name",
                              'name the job that picks the others, and list it in jobs: '
                              'pick = "pick", jobs = ["pick", ...]')
        reads = entry.get("reads_candidates")
        if reads is not None and not isinstance(reads, bool):
            raise ConfigError(file, f"{where}.reads_candidates",
                              f"is {reads!r}, not true or false",
                              "write reads_candidates = true on the workflow a queue's "
                              "candidate is read by")
        stands_for = entry.get("stands_for")
        if stands_for is not None and (
                not isinstance(stands_for, dict)
                or not all(isinstance(one, str) and one.strip()
                           for pair in stands_for.items() for one in pair)):
            raise ConfigError(file, f"{where}.stands_for",
                              f"is {stands_for!r}, not a table of job names",
                              "map each job of this run, by its name or a matrix pattern, "
                              "to the job of the target's full run it stands for: "
                              'stands_for = { "scoped-tree" = "linux", '
                              '"scoped (*)" = "linux" }')
    parts = PurePosixPath(path).parts if isinstance(path, str) else ()
    if (not isinstance(path, str) or not path.strip() or path.startswith(("/", "\\"))
            or ".." in parts or ":" in path.split("/")[0]):
        raise ConfigError(file, where,
                          f"names {path!r}, which is not a path inside the repo",
                          "give each workflow's path relative to the repo's root, "
                          "with no .. part")


def _check_ref(file, where, value, *, example: str = 'ref = "ci/{branch}"') -> None:
    """`ci.ref`, or `ci.full_ref` with its own `example`: one fixed prefix that ends in
    `/`, then `{branch}`, and nothing else."""
    from . import ci

    _check_string(file, where, value, "a branch name template")
    why = ci.ref_problem(value)
    if why is not None:
        raise ConfigError(file, where, why,
                          f"give a fixed prefix ending in / and then {{branch}}: {example}")


def _check_full_ref(file, key, value, ref, *, where) -> None:
    """`ci.full_ref`: a template under `ref`'s rules, set only beside `ref`, with a
    prefix that `ref`'s does not start with and that does not start with `ref`'s."""
    from . import ci

    _check_ref(file, key, value, example='full_ref = "ci-full/{branch}"')
    if ref is None:
        raise ConfigError(file, key, "is set with no ref beside it",
                          f'set {where}.ref too: ref = "ci/{{branch}}"')
    why = ci.overlap_problem(ref, value)
    if why is not None:
        raise ConfigError(file, key, why,
                          "give the two templates prefixes that neither start with the "
                          'other: ref = "ci/{branch}", full_ref = "ci-full/{branch}"')


def _check_finish(file, where, value) -> None:
    """The repo's finish actions: each one well formed, and no two under one id."""
    if not isinstance(value, list):
        raise ConfigError(file, where, f"is {flows.kind_of(value)}, not a list",
                          'write it as a list of actions: [ { do = "merge" } ]')
    seen = {}
    for index, action in enumerate(value):
        here = f"{where}[{index}]"
        if not isinstance(action, dict):
            raise ConfigError(file, here, f"is {flows.kind_of(action)}, not a table",
                              'write each action as a table: { do = "merge" }')
        do = action.get("do")
        if do not in _ACTION_KEYS:
            raise ConfigError(
                file, f"{here}.do",
                "is missing" if do is None else f"is {do!r}, which it cannot be",
                f"use one of {', '.join(_ACTION_KEYS)}")
        for other in action:
            if other not in _ACTION_KEYS[do]:
                raise ConfigError(
                    file, f"{here}.{other}", f"is not a key of a {do} action",
                    f"remove it; a {do} action takes " + ", ".join(_ACTION_KEYS[do]))
        if "id" not in action and do == COMMAND:
            raise ConfigError(
                file, f"{here}.id", "is missing, and a command's records are kept "
                "under its id",
                'name the action: id = "deploy"')
        if "id" in action:
            _check_string(file, f"{here}.id", action["id"], "an id", needed=do == COMMAND)
        if do == PUSH:
            _check_string(file, f"{here}.remote", action.get("remote"), "a remote's name",
                          needed=True)
        if do == COMMAND:
            flows.check_argv(file, f"{here}.argv", action.get("argv"))
            flows.check_timeout(file, f"{here}.timeout_s", action.get("timeout_s"))
            if "repeat" in action:
                _check_bool(file, f"{here}.repeat", action["repeat"])
        name = action.get("id", do)
        if name in seen:
            raise ConfigError(
                file, f"{here}.id" if "id" in action else here,
                f"is {name!r}, the id of the action at {where}[{seen[name]}] too",
                "give each action an `id` of its own")
        seen[name] = index


#: The keys each kind of finish action takes.
_ACTION_KEYS = {MERGE: ("do", "id"), PUSH: ("do", "id", "remote"),
                COMMAND: ("do", "id", "argv", "timeout_s", "repeat")}

_PROJECT_CHECKS = {
    "into": lambda file, where, value: _check_string(file, where, value, "a branch's name"),
    "land": _check_land, "check": _check_project_check, "check_by": _check_check_by,
    "check_places": _check_check_places,
    "cloud_build": _check_cloud_build,
    "cloud_check": _check_cloud_check,
    "ci": _check_ci, "finish": _check_finish,
    "shared_paths": _check_strings, "drift_ignore": _check_globs,
    "drift_merge": _check_drift_merge,
    "keep_branch": _check_bool,
    "lock_ref": lambda file, where, value: _check_string(file, where, value, "a git ref"),
    "manual_install": _check_bool,
    "private_files": _check_private_files,
    "generated_files": _check_generated_files,
    "settled_files": _check_settled_files,
    "bookkeeping": _check_bookkeeping,
    "checklist": _check_checklist, "watched_paths": _check_watched_paths,
    "verifier_brief": _check_strings}

#: How each key of a render table is checked, `defaults.render`'s and a project's.
_RENDER_CHECKS = {
    "enabled": _check_bool,
    "paths": _check_render_paths,
    "widths": lambda file, where, value: _check_widths(file, where, value,
                                                       empty_ok=False),
    "dark_widths": lambda file, where, value: _check_widths(file, where, value,
                                                            empty_ok=True),
    "pages": _check_pages,
    "max_pages": lambda file, where, value: _check_whole(file, where, value, least=0),
    "timeout_s": lambda file, where, value: _check_whole(file, where, value, least=1),
    "brief": _check_strings,
    "command": _check_render_command,
    "memory_mib": _check_memory_mib,
    "workers": _check_workers}

#: A render page's name: a module, and after a `:` the route of one view of it.
_PAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(:[^\s\x00-\x1f\x7f]+)?")

_KIND_WORDS = {"string": "a string", "bool": "a boolean", "int": "an int"}


__all__ = [
    "BASE_FIELD",
    "BRIEF_ROLES",
    "BUILD_KEYS",
    "CHECK_BY_CI",
    "CHECK_BY_CLOUD",
    "CHECK_BY_LOCAL",
    "CLOUD_BUILD_FIELDS",
    "CLOUD_BUILD_KEYS",
    "CLOUD_CHECK_FIELDS",
    "CLOUD_CHECK_KEYS",
    "CLOUD_SPLIT",
    "CLOUD_SPLIT_KEYS",
    "CLOUD_SPLIT_PARTS",
    "COMMAND",
    "DEFAULT_FINISH",
    "DRIFT_MERGE_ALWAYS",
    "DRIFT_MERGE_ON_CONFLICT",
    "GENERATED_KEYS",
    "GENERATED_TIMEOUT_S",
    "GUARD_SWITCH",
    "IGNORE_FIELD",
    "LAND_FINISH",
    "LAND_QUEUE",
    "LANES_KEY",
    "LANE_KEYS",
    "MACHINES",
    "MACHINES_INTERFACE",
    "MEMORY_FIELD",
    "MEMORY_MIB_MIN",
    "MERGE",
    "SETTLED_TIMEOUT_S",
    "MODULE",
    "MOVED_LANE_KEYS",
    "PAGE_FORM",
    "PRECHECK_KEYS",
    "PROJECT_CHECK_KEYS",
    "PROJECT_KEYS",
    "PROJECT_LANE_KEYS",
    "PUSH",
    "RENDER_KEY",
    "RENDER_KEYS",
    "RENDER_PROJECT_KEYS",
    "ROUND_KEYS",
    "SCHEMA_RESOURCE",
    "SCOPE_MEMORY_KEYS",
    "STAGE_CAPS",
    "STALL_NOTICE_MINUTES",
    "SYSTEMS",
    "WORKERS_FIELD",
    "alone",
    "build_setting",
    "check",
    "check_cap_policy",
    "check_text",
    "cloud_build",
    "cloud_check",
    "cloud_split",
    "core_pressure_max",
    "fill_figures",
    "fill_memory",
    "fill_precheck",
    "finish_actions",
    "generated_files",
    "has_merge_target",
    "has_notes_dir",
    "has_render_command",
    "lane",
    "lane_absent",
    "lane_notes",
    "load",
    "machine_notes",
    "machines_api",
    "memory_mib",
    "settled_files",
    "move_fix",
    "page_problem",
    "precheck_workers",
    "project_lanes",
    "project_setting",
    "project_table",
    "render_notes",
    "render_settings",
    "round_setting",
    "schema",
    "start_spacing",
    "system_problem",
    "target_machine",
    "workers",
]

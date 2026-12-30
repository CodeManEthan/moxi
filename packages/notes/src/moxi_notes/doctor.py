"""notes' doctor checks: `rows()`, which the announcement's `DOCTOR` names.

Repo's own rows already report, for the saved spec `notes/snapshot`, the last commit
against its interval, commits not pushed, paths left out for over an hour and files no
spec covers, and its records carry every failed pass and push. These rows don't repeat
them:

- root: `off` when notes leaves an existing folder alone, and `fail` when its Git
  registrations can't be read. Either row ends the checks. A missing folder is `warn`
  before notes' setup has run here and `fail` afterward. For a folder notes looks after,
  the row checks whether the root is a Git work tree's top.
- snapshot: a trigger is on (`snapshot.session_end` or the timer) and the saved spec equals the
  one notes' config gives. `off` when both triggers are off; `warn` when the saved spec
  differs or none is saved.
- gates: both git hook pieces registered and enabled in the notes repo; `fail` otherwise.
- filter: under `redact`, the clean filter's driver command, its attribute line and the
  interpreter it names are there, and `required` is not true. `fail` when one is missing;
  `warn` for `required = true`, for a driver written for another interpreter, and for a
  driver or attribute left behind under `leave-out`.
- allowlist: both allowlist files parse, each read where secrets accepts it (the public
  `.secrets-allow` at the root, the private `secrets-allow-private` in the common git
  dir). `fail` when either can't be read: until it is fixed no allowance applies.
  `warn` for a `.secrets-allow-private` at the root, which secrets never reads.
- topics: with projects installed, every `topic` row's folder exists and holds no `.git`;
  `off`, needing projects, without projects.
- exports: every row of the exports table keeps its rules and its clone is on `origin`'s
  default branch. `off` with no rows; `fail` naming each row with a problem; `warn` for a
  row whose passes took out files that stay in its remote's history, while the clone's
  `origin` is still the remote they were pushed to; `warn` while a row has waiting items
  from cloud sessions (`moxi notes export waiting`), or its last landing failed; `warn`
  when `export.auto_land` is on and `snapshot.timer` is off, since with no session
  running only the timer's passes land. Each row's text says when it last landed and how;
  the fix names each warning's command (`moxi notes export waiting`, `moxi notes export
  land NAME`, `moxi config set notes snapshot.timer true`).

Each fix that needs setup again names `moxi notes setup`.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator

from moxi import times
from moxi.doctor import Row

MODULE = "notes"
SETUP = "moxi notes setup"
#: `SETUP` as a row's command, and the command that shows notes' settings.
_SETUP = ["moxi", "notes", "setup"]
_CONFIG = ["moxi", "config", "notes"]
_QUOTED = re.compile(r"^'((?:[^']|'\\'')*)'")


def rows() -> Iterator[Row]:
    """Every check's row."""
    from moxi.config import ConfigError

    from . import settings
    from .setup import where
    from .spec import AgreementUnreadable, agreed

    try:
        places = settings.read()
    except ConfigError as exc:
        yield Row(MODULE, "root", "fail", f"notes' config can't be read: {exc}",
                  problem="Notes' settings cannot be read",
                  fix_words="Show notes' settings to find what is wrong, then correct it",
                  fix_command=_CONFIG)
        return
    try:
        looks_after_root = agreed(places.root)
    except AgreementUnreadable as exc:
        yield Row(MODULE, "root", "fail",
                  f"Git registrations in {places.root} can't be read: {exc}",
                  problem="Git could not say whether notes looks after the notes folder, "
                          "so it does nothing there",
                  fix_words="Check that Git runs here, then fix any problem the error "
                            "names in the folder's .git")
        return
    found = where(places.root)
    if found.exists and not looks_after_root:
        yield Row(MODULE, "root", "off", f"notes leaves {places.root} alone", SETUP)
        return
    yield _root(found)
    if found.is_top:
        yield _snapshot(places)
        yield _gates(found)
        yield _filter(found, places.settings["action"])
        yield _allowlist(found)
    else:
        why = "the notes root is no git repo's top"
        for name in ("snapshot", "gates", "filter", "allowlist"):
            yield Row(MODULE, name, "off", why, SETUP)
    yield _topics()
    yield _exports(places)


def _root(found) -> Row:
    if not found.exists:
        import moxi.modules

        if not moxi.modules.setup_ran(MODULE):
            return Row(MODULE, "root", "warn", f"notes' setup has not run here, so the "
                       f"notes root {found.root} is not made yet",
                       problem="Notes' setup has not run here, so the notes folder is "
                               "not made yet",
                       fix_words="Install notes, which runs its setup and makes the "
                                 "folder",
                       fix_command=["moxi", "install", "notes"])
        return Row(MODULE, "root", "fail", f"the notes root {found.root} is missing",
                   problem="The notes folder is missing",
                   fix_words="Make the folder again, or set another with moxi config "
                             f"set notes root PATH, then run {SETUP}")
    if not found.in_repo:
        return Row(MODULE, "root", "warn", f"{found.root} is no git repo, so snapshots "
                   "and the gates are off",
                   problem="The notes folder is not a git repo, so nothing snapshots it "
                           "and no secret check guards it",
                   fix_words="Run notes' setup, which makes the folder a git repo and "
                             "sets up both",
                   fix_command=_SETUP)
    if not found.is_top:
        inside = found.top or found.common_dir
        return Row(MODULE, "root", "warn", f"{found.root} is inside the git repo "
                   f"{inside}, not its top, so snapshots and the gates are off",
                   problem="The notes folder is inside another git repo, so nothing "
                           "snapshots it and no secret check guards it",
                   fix_words="Set root to that repo's top with moxi config set notes "
                             "root PATH, or make the notes folder a repo of its own, "
                             f"then run {SETUP}")
    return Row(MODULE, "root", "ok", f"{found.root}, a git work tree")


def _snapshot(places) -> Row:
    from moxi_repo.api import SpecError, saved_spec

    from . import spec

    s = places.settings
    auto, timer = s["snapshot.session_end"], s["snapshot.timer"]
    if not auto and not timer:
        return Row(MODULE, "snapshot", "off", "snapshot.session_end and snapshot.timer are both "
                   "off, so only moxi notes snapshot commits the notes",
                   "moxi config set notes snapshot.session_end true")
    try:
        saved = saved_spec(places.root, spec.NAME)
    except SpecError as exc:
        return Row(MODULE, "snapshot", "warn", f"the saved spec can't be read: {exc}",
                   problem="The snapshot's settings saved in the notes repo cannot be "
                           "read",
                   fix_words="Run notes' setup, which saves them again from notes' "
                             "settings",
                   fix_command=_SETUP)
    if saved is None:
        return Row(MODULE, "snapshot", "warn", f"no spec {spec.NAME} is saved in "
                   f"{places.root} yet, so moxi repo commit can't run it",
                   problem="The snapshot's settings are not saved in the notes repo "
                           "yet, so repo's commit command cannot run it",
                   fix_words="Run notes' setup, which saves them from notes' settings",
                   fix_command=_SETUP)
    if not spec.same(saved, spec.build(places)):
        return Row(MODULE, "snapshot", "warn", f"the saved spec {spec.NAME} differs from "
                   "notes' config; the next snapshot notes starts saves it",
                   problem="The snapshot's settings saved in the notes repo differ from "
                           "notes' settings",
                   fix_words="Run notes' setup, which saves the current ones, or wait "
                             "for the next snapshot notes starts, which does the same",
                   fix_command=_SETUP)
    on = " and ".join(x for x, y in (("after agent turns", auto), ("on the timer", timer))
                      if y)
    push = s["snapshot.push"]
    return Row(MODULE, "snapshot", "ok", f"{on}, at most every {s['snapshot.interval_minutes']} "
               f"min, " + (f"pushed to {push}" if push else "not pushed")
               + "; the saved spec equals the config")


def _gates(found) -> Row:
    from moxi_repo import api

    from .setup import PIECES

    try:
        listed = api.status(found.root)
    except api.Failure as exc:
        return Row(MODULE, "gates", "fail", f"the git hook pieces can't be read: "
                   f"{exc.text}",
                   problem="Notes could not read the notes repo's git hook pieces, so it "
                           "cannot tell whether secret checks run",
                   fix_words="Run notes' setup, which registers both secret checks "
                             "again and says what stops it",
                   fix_command=_SETUP)
    have = {p["id"]: p["enabled"] for p in (listed[0]["pieces"] if listed else [])}
    wrong = []
    for pid in PIECES:
        if pid not in have:
            wrong.append(f"{pid} is not registered")
        elif not have[pid]:
            wrong.append(f"{pid} is disabled")
    if wrong:
        both = len(wrong) == len(PIECES)
        return Row(MODULE, "gates", "fail", "; ".join(wrong) + f" in {found.root}, so a "
                   "secret can reach a commit or a push",
                   problem=("Both secret checks of the notes repo are missing or off, "
                            "so a secret can reach a commit or a push" if both else
                            "A secret check of the notes repo is missing or off, so a "
                            "secret can reach a commit or a push"),
                   fix_words="Run notes' setup, which registers both secret checks and "
                             "turns them on",
                   fix_command=_SETUP)
    return Row(MODULE, "gates", "ok", f"{' and '.join(PIECES)} registered and enabled")


def _driver(found) -> dict[str, str]:
    from moxi_repo.api import git

    from . import filter as clean_filter

    done = git(found.root, "config", "-z", "--get-regexp",
               rf"^filter\.{re.escape(clean_filter.DRIVER)}\.")
    out = {}
    for item in (done.stdout or "").split("\0"):
        key, _, value = item.partition("\n")
        if key:
            out[key.rsplit(".", 1)[-1].lower()] = value
    return out


def _has_attribute(found) -> bool:
    from . import filter as clean_filter

    path = os.path.join(found.common_dir, "info", "attributes")
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return clean_filter.ATTRIBUTE in fh.read().splitlines()
    except OSError:
        return False


def _filter(found, action: str) -> Row:
    from . import filter as clean_filter

    driver = _driver(found)
    process = driver.get("process")
    attribute = _has_attribute(found)
    if action != "redact":
        left = [what for what, there in (("the driver", process is not None),
                                         ("the attribute line", attribute)) if there]
        if left:
            return Row(MODULE, "filter", "warn", f"{' and '.join(left)} of the clean filter "
                       "are left from redact; under leave-out the filter redacts nothing",
                       problem="Parts of the redacting filter are left in the notes "
                               "repo, though notes is set to leave files out",
                       fix_words="Run notes' setup, which removes them",
                       fix_command=_SETUP)
        return Row(MODULE, "filter", "ok", "leave-out: no clean filter")
    missing = []
    if process is None:
        missing.append("the driver command")
    if not attribute:
        missing.append(f"the attribute line in {found.common_dir}/info/attributes")
    if missing:
        return Row(MODULE, "filter", "fail", f"action is redact, but {' and '.join(missing)} "
                   "is missing, so nothing is redacted and every file with a hit is left "
                   "out",
                   problem="Notes is set to redact, but part of its git filter is "
                           "missing, so files with a secret are left out",
                   fix_words="Run notes' setup, which puts the filter in place",
                   fix_command=_SETUP)
    quoted = _QUOTED.match(process)
    python = quoted.group(1).replace("'\\''", "'") if quoted else None
    if python is None or not os.path.exists(python):
        return Row(MODULE, "filter", "fail", f"the clean filter's interpreter "
                   f"{python or process} is missing, so nothing is redacted",
                   problem="The Python that notes' redacting filter runs with is gone, "
                           "so nothing is redacted",
                   fix_words="Run notes' setup, which writes the filter for the Python "
                             "Moxi runs on now",
                   fix_command=_SETUP)
    if driver.get("required", "").strip().lower() in ("true", "yes", "on", "1"):
        return Row(MODULE, "filter", "warn", "the clean filter is required: one file it "
                   "fails on stops every snapshot and breaks git status",
                   problem="The notes repo's redacting filter is marked required, so one "
                           "file it fails on stops every snapshot",
                   fix_words="Run notes' setup, which takes the required mark off",
                   fix_command=_SETUP)
    if process != clean_filter.process_command():
        return Row(MODULE, "filter", "warn", "the clean filter's driver was written for "
                   "another interpreter",
                   problem="The notes repo's redacting filter was set up for another "
                           "Python than the one Moxi runs on now",
                   fix_words="Run notes' setup, which writes it for this one",
                   fix_command=_SETUP)
    return Row(MODULE, "filter", "ok", "redact: the driver, its attribute and its "
               "interpreter are in place, and it is not required")


def _allowlist(found) -> Row:
    from . import judge
    from .setup import private_allowlist

    allow, problem = judge.allowlist(found.root, found.common_dir)
    stray = os.path.join(found.root, ".secrets-allow-private")
    stray_text = (f"{stray} is never read, since secrets reads the private allowlist only "
                  f"from {private_allowlist(found.common_dir)}, and a snapshot would commit "
                  "it") if os.path.lexists(stray) else None
    if problem:
        detail = (f"{problem}: until it is fixed no allowance applies, so every file with a "
                  "hit is left out and every push with one is refused")
        sentence = ("An allowlist of the notes repo cannot be read, so no "
                    "allowance applies until it is corrected")
        words = "Correct or remove the line the error names in that file"
        if not judge.private_place_ok(found.common_dir):
            detail += (f". The notes repo's git dir {found.common_dir} is not a folder "
                       "named .git, so secrets reads no private allowlist for it")
            private = private_allowlist(found.common_dir)
            if os.path.lexists(private):
                sentence = ("The notes repo's private allowlist is where secrets will "
                            "not read it, so no allowance applies")
                words = (f"Move {private} away, so that the public allowlist applies "
                         "again, or keep the notes in a repo whose git data is in its "
                         "own .git folder, where a private one is read")
        if stray_text:
            detail += f". Also, {stray_text}"
        return Row(MODULE, "allowlist", "fail", detail, problem=sentence, fix_words=words)
    if stray_text:
        return Row(MODULE, "allowlist", "warn", stray_text,
                   problem="A private allowlist in the notes folder itself is never "
                           "read, and a snapshot would commit it",
                   fix_words=f"Move its lines to {private_allowlist(found.common_dir)}, "
                             "then remove it")
    return Row(MODULE, "allowlist", "ok", f"{len(allow)} allowance lines read from "
               f".secrets-allow and {private_allowlist(found.common_dir)}")


def _topics() -> Row:
    import moxi.modules

    if not moxi.modules.available("projects"):
        return Row(MODULE, "topics", "off", "projects is not installed",
                   "moxi install projects", needs="projects")
    loaded = moxi.modules.load("projects", interface=1)
    if not loaded.ok:
        return Row(MODULE, "topics", "warn", "projects can't be loaded, so topics can't "
                   "be checked",
                   problem="The projects module is installed but notes cannot use it, so "
                           "the topics' folders are not checked",
                   fix_words="See why projects will not load",
                   fix_command=["moxi", "doctor", "projects"])
    try:
        topics = loaded.api.list_projects("topic")
    except loaded.api.Unreadable as exc:
        return Row(MODULE, "topics", "warn", f"projects can't be read: {exc}",
                   getattr(exc, "fix", None),
                   problem="Notes could not read the list of projects, so the topics' "
                           "folders are not checked")
    missing = [t.key for t in topics if not os.path.isdir(t.root)]
    repos = [t.key for t in topics
             if os.path.isdir(t.root) and os.path.lexists(os.path.join(t.root, ".git"))]
    if missing:
        return Row(MODULE, "topics", "warn", f"topic folders missing: {', '.join(missing)}",
                   problem=("The folder of a topic is missing" if len(missing) == 1
                            else "The folders of some topics are missing"),
                   fix_words="Make each folder again, or take the topic off with moxi "
                             "projects remove KEY and add it anew with moxi projects add "
                             "KEY --kind topic --create")
    if repos:
        return Row(MODULE, "topics", "warn", f"topic folders holding a .git, whose files no "
                   f"snapshot takes: {', '.join(repos)}",
                   problem=("The folder of a topic holds a git repo of its own, so no "
                            "snapshot takes its files" if len(repos) == 1 else
                            "The folders of some topics hold git repos of their own, so "
                            "no snapshot takes their files"),
                   fix_words="Move the notes out of that repo, or remove its .git")
    if not topics:
        return Row(MODULE, "topics", "ok", "no topic rows")
    noun = "topic" if len(topics) == 1 else "topics"
    return Row(MODULE, "topics", "ok", f"{len(topics)} {noun}, each a plain folder")


HISTORY_FIX = ("make a new empty private repo, clone it, point the row's clone at it, "
               "export, then delete the old repo")


def _also(steps: list[tuple[str, list[str]]]) -> str:
    """The steps after a fix's first, each `(words, command)`, as the end of its words:
    every step with its command spelled out, since the row's command is the first's."""
    from moxi.terminal import pasted_line

    return "".join(f"; also run {pasted_line(command)} to {words[0].lower()}{words[1:]}"
                   for words, command in steps)


def _exports(places) -> Row:
    from moxi.config import ConfigError

    from . import export, export_state, exports

    try:
        table = exports.rows(places=places)
    except ConfigError as exc:
        return Row(MODULE, "exports", "fail", f"the exports table can't be read: {exc}",
                   problem="Notes' table of exports cannot be read, so no notes folder "
                           "is exported",
                   fix_words="Show notes' settings to find what is wrong in the "
                             "exports table, then correct it",
                   fix_command=_CONFIG)
    if not table:
        return Row(MODULE, "exports", "off", "no export rows, so no notes folder is "
                   "exported")
    from . import land

    problems, history, fine, waits = [], [], [], []
    # Each warning's sentence, and its remedy as words and a command, in the detail's
    # order.
    said: list[str] = []
    steps: dict[tuple[str, ...], str] = {}
    for row in table:
        seen = export.describe(row, places)
        problem = seen.problem
        if problem is None:
            try:
                export.check_clone(row.clone)
            except export.Refusal as exc:
                problem = exc.reason
        if problem:
            problems.append(f"{row.name}: {problem}")
            continue
        kept = export_state.read(row.name)["history"] or {}
        if kept.get("files") and seen.remote and kept.get("remote") == seen.remote:
            history.append(f"{row.name}: {kept['files']} files taken out stay in "
                           f"{export.remote_label(seen.remote)}'s history")
        state = export_state.read(row.name)
        open_items = [i for i in state["waiting"] if land.item_open(i, places.root)]
        if open_items:
            waits.append(f"{row.name}: {len(open_items)} waiting from cloud sessions "
                         f"(moxi notes export waiting {row.name})")
            said.append("Notes from cloud sessions wait for you to look at them")
            steps.setdefault(("moxi", "notes", "export", "waiting"),
                             "List what landing wrote or left for you to look at")
        last = state["land"] or {}
        if last and not last.get("ok"):
            waits.append(f"{row.name}: the last landing, at {times.moment(last.get('at'))}, ended: "
                         f"{last.get('line')}")
            said.append("The last landing of notes from cloud sessions did not "
                        "succeed")
            steps.setdefault(("moxi", "notes", "export", "land", row.name),
                             f"See what landing {row.name} would do, then run it "
                             "again with --apply to land")
        landed = (f", last landed {times.moment(last.get('at'))} ({last.get('line')})" if last
                  else ", never landed")
        fine.append(f"{row.name} to {export.remote_label(seen.remote)}, last pushed "
                    f"{times.moment(seen.made) if seen.made else 'never'}{landed}")
    pushed = any(export_state.read(row.name)["made"] for row in table)
    if (pushed and places.settings["export.auto_land"]
            and not places.settings["snapshot.timer"]):
        waits.append("export.auto_land is on and snapshot.timer is off: notes from cloud "
                     "sessions land only while a session here runs a snapshot pass")
        said.append("Notes from cloud sessions land only while a session runs here, "
                    "because the snapshot timer is off")
        steps.setdefault(("moxi", "config", "set", "notes", "snapshot.timer", "true"),
                         "Turn the snapshot timer on")
    rest = [(words, list(command)) for command, words in steps.items()]
    if problems:
        return Row(MODULE, "exports", "fail", "; ".join(problems + history + waits),
                   problem=("An export cannot run as it is set up" if len(problems) == 1
                            else "Some exports cannot run as they are set up"),
                   fix_words="List the exports with what is wrong with each",
                   fix_command=["moxi", "notes", "export", "list"])
    if history:
        said.insert(0, "Files that an export took out still stay in the history of "
                       "its remote")
    warning = ". ".join(dict.fromkeys(said))
    if history:
        return Row(MODULE, "exports", "warn", "; ".join(history + waits), problem=warning,
                   fix_words=HISTORY_FIX[0].upper() + HISTORY_FIX[1:] + _also(rest))
    if waits:
        (words, command), *rest = rest
        return Row(MODULE, "exports", "warn", "; ".join(waits), problem=warning,
                   fix_words=words + _also(rest), fix_command=command)
    noun = "row" if len(fine) == 1 else "rows"
    return Row(MODULE, "exports", "ok", f"{len(fine)} {noun}: " + "; ".join(fine))


__all__ = ["rows"]

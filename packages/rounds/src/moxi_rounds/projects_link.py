"""rounds' link with projects (contribution interface 3): the remove refusal, the question
an add puts, and what rounds lets go of when a project is removed.

projects reads this module through its `moxi.projects` entry-point group.

**The remove refusal.** projects asks `refuse_remove(project)` before it removes a
project. rounds answers with one sentence while a build of any round, open, finished or
dropped, has that project as its repo: a build's record is the round's history, kept for
good, and its repo is read by its project key. So a project is never removed from under
the rounds that built in it. The answer reads every round's log in every project's
rounds folder and nothing else: no write and no subprocess. A log that can't be read
can't say whether a build of it names the project, so it refuses the remove too, and the
sentence names it.

**The question.** At an add, `questions(fields)` puts one: keep track of the project's
work with rounds, yes or no, yes suggested. `answer` acts on it: yes puts the project's
key in `tracked_projects`, no takes every spelling of it out of the list, keys matched in
any case. Where a no can't read or write the list, it returns the sentence `on_removed`
returns: the list may still hold the key, and the command that takes it off. A yes that
can't read or write the list raises `moxi.config.ConfigError`, and projects names the
question's `later`, the command that adds the key. An add with nobody to ask turns
nothing on: projects prints that same `later`. The question is not put at a set.

**A removed project.** `on_removed(project)` takes every spelling of the project's key
out of `tracked_projects`, so a new project of that name starts untracked. It leaves the
project's own `[projects.<key>]` table, which is the person's. Where the list can't be
read or written it returns the sentence that names what stayed and the command that
clears it.
"""

from __future__ import annotations

from moxi.config import ConfigError

from . import builds, folders, log
from . import settings as own
from . import state as states
from .errors import NoLog, RoundsError

#: The version of projects' contribution contract this module implements.
INTERFACE = 3

#: The question's key, and its two answers.
TRACK = "track"
YES, NO = "yes", "no"
#: Who the list's changes are recorded as made by.
BY = "rounds"


def refuse_remove(project) -> str | None:
    """One sentence naming the builds whose repo is `project` (projects' `Project`)
    and the rounds that hold them, and the round logs that can't be read, or None when
    there is neither."""
    key = project.key.casefold()
    count, held, unreadable = 0, [], []
    homes, _unplaced = folders.homes()
    for home in homes:
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            try:
                events = log.read_round(log.round_log(home.round_dir(slug)))
                found = builds.builds(states.fold(events))
            except NoLog:  # removed since the folder was listed
                continue
            except RoundsError:
                unreadable.append(name)
                continue
            mine = [one for one in found if one.repo.casefold() == key]
            if mine:
                count += len(mine)
                held.append(name)
    said = []
    if count:
        said.append(f"project {project.key} is the repo of {count} "
                    f"build{'s' if count != 1 else ''} of {', '.join(held)}, open or "
                    "ended, and a build stays on its round's record for good, so the "
                    "project stays while they do")
    if unreadable:
        said.append(f"the round log{'s' if len(unreadable) != 1 else ''} of "
                    f"{', '.join(unreadable)} can't be read, so whether a build there "
                    "names it is not known; moxi doctor rounds names the way back")
    return "; ".join(said) or None


def _adding(key: str) -> str:
    return f"moxi config set rounds {own.TRACKED} --add {key}"


def _removing(key: str) -> str:
    return f"moxi config set rounds {own.TRACKED} --remove {key}"


def _staying(key: str, exc: ConfigError) -> str:
    """The one sentence when `tracked_projects` can't be read or written for `key`:
    the list may still hold it, and the command that takes it off."""
    return (f"rounds' {own.TRACKED} may still hold {key} ({exc}); to take it "
            f"off: {_removing(key)}")


def questions(fields):
    """The one question of an add of the project `fields["key"]`."""
    return [{"key": TRACK, "text": "Keep track of this project's work with rounds?",
             "choices": [YES, NO], "suggested": YES, "later": _adding(fields["key"])}]


def answer(project, key, value):
    """Act on `value` for the question `key` about `project`, just added: yes puts its
    key in `tracked_projects`, no takes it out. Returns what it did. A no whose list
    can't be read or written returns the sentence that names the list and the command
    that takes the key off. A yes whose list can't be read or written raises
    `moxi.config.ConfigError`."""
    if key != TRACK:
        return None
    if value == YES:
        own.track(project.key, by=BY)
        return (f"{project.key} is tracked with rounds: a round opened there with no "
                "flow named follows the flow track unless the project sets its own")
    try:
        taken = own.untrack(project.key, by=BY)
    except ConfigError as exc:
        return _staying(project.key, exc)
    if taken:
        return f"{project.key} is no longer tracked with rounds"
    return None


def on_removed(project) -> str | None:
    """Take the key of `project`, just removed, off `tracked_projects`. Returns None, or
    where the list can't be read or written the sentence that names what stayed and the
    command that clears it."""
    try:
        own.untrack(project.key, by=BY)
    except ConfigError as exc:
        return _staying(project.key, exc)
    return None


__all__ = ["INTERFACE", "answer", "on_removed", "questions", "refuse_remove"]

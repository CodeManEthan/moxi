"""New agent's choice `Its own folder`: `GET /api/agents-dir` and `POST /api/new-agent`.

The launcher reaches projects only through `moxi.modules.load("projects", interface=4)`,
after `available` says it is installed: never an import. projects absent, older than
interface 4, or not loading is no folder of its own (`own_folder` false), and the act is
refused; New agent's other choices go on through `/api/preset` as before.

`GET /api/agents-dir` answers what projects' `agents_dir()` says: the agents folder, whether
it is there, and why it can't be used now. It makes nothing.

`POST /api/new-agent` makes an agent its own folder in one press, in this order:

1. projects at interface 4, else refused;
2. the presets file read once: a seat preset whose name or `identity` is the name, case
   ignored, refuses, and so does the check (`presets.check_preset`) of the seat preset to
   come at level error, leaving out the project it names, which the next step makes, and
   the preset name's rule, which projects' name rule holds with its own words. A name only
   a project preset or the launch log knows, or that runs now, is no refusal: the agents
   list joins them in one row;
3. projects' `make_agent_project(name, from_page=True)`: the folder under the agents
   folder and the project of kind `agent` at it;
4. the seat preset, `{identity: name, project: name}`, and the body's `start_text_off`
   where it gives one, an empty list too, saved new (`presets.save` with `create=True`)
   under the presets file's lock; the check of step 2 checks that list as well, so one
   that names `launcher` is refused before anything is made;
5. when step 4 raises anything, an interrupt included, projects' `take_back` of what step 3
   made, and the refusal with `left`, each sentence of what stays, and then no hint; an
   interrupt is raised again after it.

A refusal's hint is a whole sentence, as the form shows it after the problem.

The preset comes last because its write is one atomic replacement of the file: when it
fails there is nothing of it to undo, and no code here takes a preset out. The project
stands before it, so the preset never names a project that isn't there. projects'
refusals keep projects' words (`AgentNotMade`), not those `presets` gives a read.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from moxi import modules
from moxi.config import ConfigError

from . import pagehandlers, presets, start_text
from .catalog import Refused

#: The projects interface that makes an agent its own folder.
PROJECTS_INTERFACE = 4
#: The calls of that interface this module asks.
_CALLS = ("agents_dir", "make_agent_project", "take_back")

NO_PROJECTS = ("An agent with its own folder needs Moxi's projects module, at a version "
               "that can make one.")
NO_PROJECTS_HINT = "Install or update it with moxi install projects."


class AgentNotMade(Refused):
    """projects did not make the agent's folder or project: `problem` and `hint` are
    projects' `reason` and `fix`. A store locked past the wait is `busy`."""

    code = "agent-not-made"

    def __init__(self, problem: str, hint: str | None, *, busy: bool = False):
        super().__init__(None, problem, hint or "")
        if busy:
            self.code = "busy"


def projects() -> Any | None:
    """projects' API at interface 4, or None while projects is absent, older or won't
    load."""
    if not pagehandlers._available()(pagehandlers.PROJECTS):
        return None
    found = modules.load(pagehandlers.PROJECTS, interface=PROJECTS_INTERFACE)
    if not found.ok or found.api is None:
        return None
    if not all(callable(getattr(found.api, name, None)) for name in _CALLS):
        return None
    return found.api


# -- GET /api/agents-dir ----------------------------------------------------------------------

def _no_agents_dir(**answer: Any) -> dict[str, Any]:
    return {"own_folder": False, "path": None, "exists": False, "problem": None, "hint": None,
            **answer}


def agents_dir_now() -> dict[str, Any]:
    """`/api/agents-dir`'s answer: whether New agent can offer an agent its own folder, and
    where it would go, from projects' `agents_dir()`."""
    found = projects()
    if found is None:
        return pagehandlers._up(**_no_agents_dir())
    place = found.agents_dir()
    return pagehandlers._up(own_folder=True, path=_text(place.path),
                            exists=place.exists is True, problem=_text(place.reason),
                            hint=_text(place.fix))


def read_agents_dir(call: Any) -> dict[str, Any]:
    """`GET /api/agents-dir`: where a new agent's own folder would go. Makes nothing."""
    with call.busy("read"):
        try:
            return agents_dir_now()
        except Exception as exc:
            return pagehandlers._failed(exc, "reading the agents folder failed", **_no_agents_dir())


# -- POST /api/new-agent ----------------------------------------------------------------------

def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _sentence(text: str) -> str:
    text = text.rstrip()
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _values(name: str, off: Sequence[str] | None = None) -> dict[str, object]:
    """The seat preset a new agent with its own folder saves: its comms name and its
    project, both the name, and `off` as its `start_text_off` where given, as it is."""
    values: dict[str, object] = {"identity": name, "project": name}
    if off is not None:
        values[start_text.ROW] = list(off)
    return values


def _not_saved(detail: Mapping[str, Any]) -> dict[str, Any]:
    """A preset refusal's detail with its problem said as the agent's settings not saved."""
    return {**detail, "problem": f"The agent's settings could not be saved: "
                                 f"{_sentence(str(detail['problem']))}"}


def _preset_refusal(exc: BaseException) -> dict[str, Any]:
    """The refusal of a preset that can't be checked or saved, in the launcher's words."""
    detail = pagehandlers._refusal(exc)
    if isinstance(exc, ConfigError):
        what = f"its {exc.key}" if isinstance(exc.key, str) and exc.key else "the presets file"
        detail = {**detail, "problem": f"{what} {exc.problem}"}
    return _not_saved(detail)


#: The code of a preset's name that is no preset name.
BAD_NAME = "bad-name"


def _judged_by_projects(problem: presets.Problem) -> bool:
    """Whether the seat preset's `problem` is one projects answers in the next step: the
    project it names, which that step makes, and a name no preset may have, which
    projects' own name rule refuses too (its alphabet is the preset name's, with more
    refused), in its own words."""
    return ((problem.key == "project" and problem.code == presets.UnknownProject.code)
            or (problem.key is None and problem.code == BAD_NAME))


def check_seat(found: presets.Presets, name: str,
               available: Callable[[str], bool], *,
               off: Sequence[str] | None = None) -> None:
    """Refuse `name` when a seat preset holds it, as its name or its `identity`, case
    ignored, or when the seat preset to come, with `off` as its `start_text_off` where
    given, fails its check at level error, apart from what projects answers next
    (`_judged_by_projects`). Raises `AgentNotMade`, `presets.Unsaved` or a refusal of
    the list (`start_text.refuse`)."""
    folded = name.casefold()
    for seat_name in sorted(found.seats):
        seat = found.seats[seat_name]
        identity = seat.values.get("identity")
        if seat_name.casefold() == folded or (isinstance(identity, str)
                                              and identity.casefold() == folded):
            raise AgentNotMade(f"The name {name} is taken by the seat preset {seat_name}.",
                               "Pick another name.")
    preset = presets.Preset("seat", name, _values(name, off))
    problems = [problem for problem in presets.check_preset(
        preset, defaults=found.defaults, available=available)
        if not _judged_by_projects(problem)]
    if any(problem.level == presets.ERROR for problem in problems):
        raise presets.Unsaved(problems)


def _hint(hint: object) -> str:
    """`hint` as the whole sentence the page shows after the problem."""
    text = str(hint or "").strip()
    return _sentence(text[:1].upper() + text[1:]) if text else ""


def _answer(name: str, **answer: Any) -> dict[str, Any]:
    """The answer for `name`. A refusal's hint is a whole sentence, and none while `left`
    holds anything: the name is taken then, so a second try is refused, and `left` says
    what to do."""
    refused = answer.get("refused")
    if refused is not None:
        answer["refused"] = {**refused, "hint": "" if answer.get("left") else _hint(
            refused.get("hint"))}
    return {"refused": None, "name": name, "path": None, "left": [], "warnings": [],
            **answer}


def _take_back(api: Any, made: Any) -> list[str]:
    """What stays of `made` once projects has taken it back, a sentence each."""
    try:
        return [str(line) for line in api.take_back(made)]
    except Exception as exc:  # noqa: BLE001 - a take-back that fails says what stays
        pagehandlers._log_once(exc, "taking back a new agent's folder failed")
        return [f"The project {made.project.key} and its folder {made.project.root} may "
                "still be there. Look on the Projects page."]


def new_agent(body: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/new-agent`'s answer for `body`: the agent made with its own folder, its
    project and its seat preset, or the refusal, with what stays of what was made (the
    module doc)."""
    name = str(body["name"])
    given = body.get(start_text.ROW)
    off = None if given is None else [str(one) for one in given]
    api = projects()
    if api is None:
        return _answer(name, refused=pagehandlers._refusal(
            AgentNotMade(NO_PROJECTS, NO_PROJECTS_HINT)))
    available = pagehandlers._available()
    try:
        check_seat(presets.read(), name, available, off=off)
    except AgentNotMade as exc:
        return _answer(name, refused=pagehandlers._refusal(exc))
    except pagehandlers.REFUSALS as exc:
        return _answer(name, refused=_preset_refusal(exc))
    try:
        made = api.make_agent_project(name, from_page=True)
    except api.ProjectsError as exc:
        refusal = AgentNotMade(str(exc.reason), exc.fix, busy=isinstance(exc, api.Busy))
        return _answer(name, refused=pagehandlers._refusal(refusal))
    try:
        presets.save("seat", name, _values(name, off), create=True, available=available)
    except BaseException as exc:
        left = _take_back(api, made)
        if isinstance(exc, pagehandlers.REFUSALS):
            return _answer(name, refused=_preset_refusal(exc), left=left)
        if not isinstance(exc, Exception):
            raise
        return _answer(name, refused=pagehandlers._unexpected(
            exc, "saving a new agent's seat preset failed"), left=left)
    return _answer(name, path=str(made.project.root),
                   warnings=[str(line) for line in made.warnings])


def save_new_agent(call: Any) -> dict[str, Any]:
    """`POST /api/new-agent`: one agent made with its own folder, its project and its seat
    preset, under the preset hold, so the page server doesn't stop in the middle."""
    with call.busy("preset"):
        try:
            return new_agent(call.body)
        except Exception as exc:
            return _answer(str(call.body.get("name", "")),
                           refused=pagehandlers._unexpected(exc, "a new agent from the page "
                                                                 "failed"))


__all__ = ["BAD_NAME", "NO_PROJECTS", "NO_PROJECTS_HINT", "PROJECTS_INTERFACE", "AgentNotMade",
           "agents_dir_now", "check_seat", "new_agent", "projects", "read_agents_dir",
           "save_new_agent"]

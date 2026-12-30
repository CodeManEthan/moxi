"""The Landed line: one mail per finish that puts a stage's build on its target.

`Landed: <round> <stage> is on <target> (<commit>, batch <id>).` goes to the comms names
the build's project lists in `landed_to` (`defaults.landed_to`, a project's own table
overriding it), less any name another notice telling that same landing already reaches.
`, batch <id>` appears only for a lander's landing. `<commit>` is the landing: the merge
a finish made or found on the target, or the lander's merge of that member.

**Switches.** When the landing has switches (`switches`), the line says what of them is
still off (`off_of`): the stage's own, and, at the landing that leaves no stage of the
plan unfinished, the ones with no stage. With any of them open it begins `Landed, still
off:`, and groups follow the landing: `Yours:` (the operator's steps, each with its
`how`), `Lead's:`, `Yours to mark off:`, `Lead's to mark off:`,
`Your answer, on or off:` (a step that waits on the operator's
answer), `Off by your ruling:` and `Not switches:` (each with its reason). A line that
says anything of switches goes to every `landed_to` name, the ones another notice of
the landing reached included. With no switch the line is as above.

Two more lines go to the `landed_to` names of the switch's stage's project (each
project of the plan for a switch with no stage):

- `Still off: <round> <stage>.` with the same groups, once, when a switch is recorded or
  given a stage after that stage finished (`tell_still_off`);
- `On: <round> <stage>, N1 N2 done.`, when a mark closes the last open step of a
  landed stage, or of the switches with no stage (`tell_on`).

Two callers send it, each once its finish is on record:

- a plain `moxi rounds finish` (`finishing.finish`), after it records `finish.done`
  with a merge action `ok` or `found`, to every `landed_to` name;
- the lander, after a landed member's end (`batching`), to the `landed_to` names its
  own notice of that member's end did not reach; a resumed landing sends it again for
  each member already recorded landed, so a pass that died before the send sends it.

It goes through comms' teller under the key `("landed", <round>, <stage>, <tip>)`, the
tip `finish.done` records, so a finish run again, or a lander pass that dies after the
send, sends no second; the Still off line's key names the switch and its stage, and the
On line's the mark's line in the log. The round notice timer (`notice_timer`) retries
each send comms couldn't take. With `landed_to` empty, or no name left, nothing is loaded or sent. With
no comms installed nothing is sent, and the finish's own record stands.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from . import builds, questions, switches, telling
from . import settings as own
from . import stages as planned
from . import state as states
from .errors import UnfencedTest

#: The first segment of every Landed line's teller key, the Still off and On lines'
#: included.
KEY = "landed"
#: The setting naming who gets the Landed line.
SETTING = "landed_to"
#: The second segment of a Still off line's teller key.
STILL_OFF = "still off"
#: The second segment of an On line's teller key.
ON = "on"


def names(settings, repo: str) -> list[str]:
    """The comms names the project `repo` sends its Landed line to, in order, each once."""
    return list(dict.fromkeys(str(one) for one in own.build_setting(settings, repo,
                                                                      SETTING) if one))


def names_of(state: states.State, stage: str | None, settings) -> list[str]:
    """The `landed_to` names of the project `stage` is built in, in order, each once;
    for no stage, those of every project the round's plan builds in."""
    repos: list[str] = []
    for one in planned.in_plan(state):
        if stage is not None and one.id != stage:
            continue
        build = builds.current(state, one.id)
        repo = build.repo if build is not None else one.repo
        if repo:
            repos.append(repo)
    return list(dict.fromkeys(found for repo in dict.fromkeys(repos)
                              for found in names(settings, repo)))


# -- what is still off -------------------------------------------------------------------

#: The groups a line names switches in, in the order it says them: the field of `Off`
#: and the words before it.
GROUPS = (("yours", "Yours"), ("leads", "Lead's"),
          ("your_marks", "Yours to mark off"),
          ("lead_marks", "Lead's to mark off"),
          ("answer", "Your answer, on or off"),
          ("ruled_off", "Off by your ruling"), ("not_switches", "Not switches"))


@dataclass(frozen=True)
class Off:
    """What a line says of a landing's switches, each group's items in the order
    recorded: the operator's open steps (`yours`), the lead's (`leads`), the steps that
    wait on the operator's answer (`answer`), answered-off install questions waiting
    only on the operator's or lead's mark (`your_marks`, `lead_marks`), the switches
    the operator ruled off (`ruled_off`) and the rows found not switches
    (`not_switches`)."""

    installs: tuple[switches.Switch, ...] = ()
    yours: tuple[str, ...] = ()
    leads: tuple[str, ...] = ()
    your_marks: tuple[str, ...] = ()
    lead_marks: tuple[str, ...] = ()
    answer: tuple[str, ...] = ()
    ruled_off: tuple[str, ...] = ()
    not_switches: tuple[str, ...] = ()

    @property
    def is_open(self) -> bool:
        """Some step is still open: the landing is still off."""
        return bool(self.installs or self.yours or self.leads
                    or self.your_marks or self.lead_marks
                    or self.answer)

    def said(self) -> str:
        """The groups as sentences, `Yours: N2 ...: how. Lead's: N1 ...`; empty for
        none."""
        return " ".join(f"{words}: {'; '.join(getattr(self, field))}."
                        for field, words in GROUPS if getattr(self, field))


def _item(one: switches.Switch, how: str | None) -> str:
    """`one` as an item of its group, with `how` its step is done when given: the
    turn-on how for a step that turns it on, the turn-off how for one that turns it
    off (`switches.step_how`)."""
    turn = "turn off " if one.step == switches.OFF else ""
    said = f"{one.id} {turn}{one.line()}"
    return f"{said}: {how}" if how else said


def off_from(listed: Iterable[switches.Switch], *,
             core: switches.Core | None = None) -> Off:
    """What a line says of the switches `listed`; reads the core, once per module, for
    who owes each open step and what (`switches.obligation`). A switch turned on, or
    whose stage left the plan, is not named."""
    found: dict[str, list[str]] = {field: [] for field, _words in GROUPS}
    installs: list[switches.Switch] = []
    with switches.one_show_per_module():
        _sort_into(found, installs, listed, core)
    return Off(installs=tuple(installs),
               **{field: tuple(items) for field, items in found.items()})


def _sort_into(found: dict[str, list[str]], installs: list[switches.Switch],
               listed: Iterable[switches.Switch], core: switches.Core | None) -> None:
    for one in listed:
        if one.state == switches.NOT_SWITCH:
            found["not_switches"].append(
                f"{one.id}{' ' + one.key if one.key else ''}"
                f"{f' ({one.what})' if one.what else ''}")
        elif one.state == switches.RULED_OFF:
            found["ruled_off"].append(one.id)
        elif one.is_open and one.kind == switches.INSTALL:
            installs.append(one)
        elif one.is_open:
            owed = switches.obligation(one, core)
            if owed is not None and owed.what == switches.MARK_OWED:
                field = "your_marks" if owed.by == switches.OPERATOR else "lead_marks"
                item = f"{one.id} {one.line()}"
            else:
                by = None if owed is None else owed.by
                what = None if owed is None else owed.what
                field = ("answer" if what == switches.ANSWER_OWED else
                         "yours" if by == switches.OPERATOR else "leads")
                item = _item(one, None if owed is None or field != "yours"
                             else owed.how)
            found[field].append(item)


def of_landing(state: states.State, stage: str) -> tuple[switches.Switch, ...]:
    """The switches a landing of `stage` names: the stage's own, and, when no stage of
    the plan is left unfinished, the ones with no stage."""
    finished = questions.finished_stages(state)
    plan = [one.id for one in planned.in_plan(state)]
    last = bool(plan) and all(one in finished for one in plan)
    return tuple(one for one in switches.of_round(state)
                 if one.stage == stage or (last and one.stage is None))


def off_of(state: states.State, stage: str, *, core: switches.Core | None = None) -> Off:
    """What the Landed line of `stage` says of its switches (`of_landing`); reads the
    core only for an open switch."""
    return off_from(of_landing(state, stage), core=core)


def text(name: str, stage: str, *, target: str, commit: str,
         batch: str | None = None, off: Off | None = None) -> str:
    """The Landed line of `name`'s `stage`, on `target` at `commit`, from `batch` when a
    lander landed it, saying what of its switches is still off (`off`)."""
    where = commit[:12] + (f", batch {batch}" if batch else "")
    install = None if off is None or not off.installs else off.installs[0]
    head = ("Landed, not installed yet" if install is not None else
            "Landed, still off" if off is not None and off.is_open else "Landed")
    line = f"{head}: {name} {stage} is on {target} ({where})."
    if install is not None:
        how = (install.how or "update the install").strip().rstrip(".")
        line += (f" The install at {install.prefix or 'the recorded prefix'} doesn't "
                 f"carry it yet ({install.id}); {how}.")
    said = "" if off is None else off.said()
    return f"{line} {said}" if said else line


def key(name: str, stage: str, tip: str) -> tuple[str, str, str, str]:
    """The teller key of the Landed line of the finish of `name`'s `stage` at `tip`."""
    return (KEY, name, stage, tip)


def _send(what: str, line_key: tuple[str, ...], to: Iterable[str], line: str, *,
          fields: dict, comms: Any, say: Callable[[str], None]) -> Any | None:
    """Send `line` to the names `to` once under `line_key`; comms' record of it, or None
    when `to` is empty, comms is not installed, or the send could not be recorded (`say`
    says why, naming the line as `what`)."""
    recipients = list(dict.fromkeys(one for one in to if one))
    if not recipients:
        return None
    api = telling.comms_api() if comms is telling.LOAD else comms
    if api is None:
        say(f"comms is not installed, so {what} was not sent")
        return None
    try:
        return api.tell(telling.MODULE, telling.SENDER, line_key, recipients, line,
                        split=True, retry_reserved=True, fields=fields)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001  (what was recorded stands; the line is said unsent)
        say(f"{what} could not be sent: {exc}")
        return None


def tell(name: str, stage: str, tip: str, *, target: str, commit: str,
         to: Iterable[str], batch: str | None = None, off: Off | None = None,
         comms: Any = telling.LOAD, say: Callable[[str], None] = print) -> Any | None:
    """Send the Landed line of the finish of `name`'s `stage` at `tip` to the names
    `to`, once per finish, saying what of its switches is still off (`off`), and return
    comms' record of it. None when `to` is empty, comms is not installed, or the send
    could not be recorded (`say` says why); a finish stands whatever happens here."""
    return _send(f"the Landed line of {name} {stage}", key(name, stage, tip), to,
                 text(name, stage, target=target, commit=commit, batch=batch, off=off),
                 fields={"round_name": name, "stage": stage, "tip": tip}, comms=comms,
                 say=say)


def _whose(name: str, stage: str | None) -> str:
    return f"{name} {stage}" if stage else name


def still_off_text(name: str, one: switches.Switch, *,
                   core: switches.Core | None = None) -> str:
    """The Still off line of the switch `one` of `name`, recorded after its stage
    landed."""
    said = off_from((one,), core=core).said()
    return f"Still off: {_whose(name, one.stage)}." + (f" {said}" if said else "")


def tell_still_off(name: str, one: switches.Switch, *, to: Iterable[str],
                   core: switches.Core | None = None, comms: Any = telling.LOAD,
                   say: Callable[[str], None] = print) -> Any | None:
    """Send the Still off line of the switch `one` of `name` to the names `to`, once
    per switch and stage, when `one` is open; comms' record of it, or None as `tell`
    gives it."""
    if not one.is_open:
        return None
    to = list(to)
    if not any(to):
        return None
    line_key = (KEY, STILL_OFF, name, one.id, *((one.stage,) if one.stage else ()))
    return _send(f"the Still off line of {name} {one.id}", line_key, to,
                 still_off_text(name, one, core=core),
                 fields={"round_name": name, "stage": one.stage, "switch": one.id},
                 comms=comms, say=say)


def on_text(name: str, stage: str | None, listed: Iterable[switches.Switch]) -> str:
    """The On line of `name`'s `stage` (None for the switches with no stage): the
    switches `listed` turned on, and those ruled off."""
    listed = tuple(listed)
    done = [one.id for one in listed if one.state == switches.DONE]
    ruled = [one.id for one in listed if one.state == switches.RULED_OFF]
    parts = ([f"{' '.join(done)} done"] if done else []) + (
        [f"off by your ruling: {' '.join(ruled)}"] if ruled else [])
    return f"On: {_whose(name, stage)}, {'; '.join(parts)}."


def tell_on(name: str, state: states.State, one: switches.Switch, at: int, *,
            to: Iterable[str], comms: Any = telling.LOAD,
            say: Callable[[str], None] = print) -> Any | None:
    """Send the On line of `one`'s stage of `name` to the names `to` when the mark on
    the log's line `at` closed the last open step of that stage, as the log `state`
    stands after it (of the switches with no stage, for `one` with none); once per
    mark. None when no line is owed, or as `tell` gives it."""
    if one.is_open or not switches.is_due(state, one):
        return None
    if any(other.stage == one.stage for other in switches.steps_of(state)):
        return None
    to = list(to)
    if not any(to):
        return None
    group = [other for other in switches.of_round(state) if other.stage == one.stage]
    line_key = (KEY, ON, name, one.stage or "none", str(at))
    return _send(f"the On line of {_whose(name, one.stage)}", line_key, to,
                 on_text(name, one.stage, group),
                 fields={"round_name": name, "stage": one.stage, "switch": one.id},
                 comms=comms, say=say)


def retry(comms: Any) -> tuple:
    """Try again each Landed line comms couldn't take yet, within the teller's bound;
    what comms gives back, empty with no comms."""
    if comms is None:
        return ()
    return tuple(comms.retry_told(telling.MODULE, prefix=(KEY,)))


__all__ = ["GROUPS", "KEY", "ON", "Off", "SETTING", "STILL_OFF", "key", "names",
           "names_of", "of_landing", "off_from", "off_of", "on_text", "retry",
           "still_off_text", "tell", "tell_on", "tell_still_off", "text"]

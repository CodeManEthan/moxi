"""A launch's lead: the agent that counts as its lead where the launch declares no
director, which comms' wrappers take on `--lead` to say who may steer the session
(`steered_by = director`).

The lead is found, never claimed: an agent's name comes from comms' proof
(`caller_identity`), or from the name a queued run's job notifies, never from a variable,
a flag, an actor, a declaration's owner or a user of the computer. It is for steering
only: nothing that reads a launch's directors (notices, relaunch rights, keep-warm, the
watch) reads it.

`find(request, resolved, env=...)` answers it once for a launch or a preview, after the
rows are resolved, and only for a launch with a comms name. The first case that fits
decides:

- a resume or a relaunch (a replay that is no fork): the lead its row records (`LEAD`,
  read back as `api.Replayed.lead`), whoever makes it again, and none where none is
  recorded; nothing is looked up;
- a launch that declares a director (its `director` row): none; comms' machine-wide
  policy directors don't count as declared;
- a queued run (`LaunchRequest.queued`): the name its job notifies
  (`LaunchRequest.notify`), as `notified` judges it; the process that runs the queue is
  never asked who it is;
- a launch from the page (`from_page`) or asked from another machine (`remote`): none,
  and nothing is looked up;
- any other launch, a fork included: the agent in whose session the asking process
  runs, as comms proves it with that process's environment (`caller_identity`); none
  where comms can't, or doesn't answer, or raises.

When the launcher asks for proof, it waits for comms' claim holder to answer or time out.
A failed lookup gives no lead and the launch goes on.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: The key a launch's values keep its lead under, qualified as it was found; no key for
#: a launch with none. No catalog row has this name, and a replay reads it from its row.
LEAD = "lead"
#: Why a queued run's notified name is no lead: it names the run itself.
ITSELF = "itself"
#: Why a queued run's notified name is no lead: it is no comms name.
NOT_A_NAME = "not-a-name"
#: Stands for comms' API read here, the default of `find`'s `comms`.
LOOK = object()


def find(request: Any, resolved: Any, *, env: Mapping[str, str],
         comms: Any = LOOK) -> str | None:
    """The lead of the launch `request` asks for, resolved as `resolved`, or None (see
    the module's text). `env` is the environment of the process that asked, before
    anything is cleaned. `comms` stands in for comms' API, read only when it is needed."""
    identity = getattr(resolved, "identity", None)
    if not identity:
        return None
    if getattr(request, "replay", False) and not getattr(request, "fork_of", None):
        return getattr(resolved, "lead", None)
    if getattr(resolved, "values", {}).get("director"):
        return None
    if getattr(request, "queued", False):
        api = _comms(comms)
        lead, _why = notified(api, getattr(request, "notify", None), str(identity),
                              getattr(resolved, "scope", None))
        return lead
    if getattr(request, "from_page", False) or getattr(request, "remote", None) is not None:
        return None
    return proven(_comms(comms), env)


def recorded(values: Mapping[str, object]) -> str | None:
    """The lead a launch's stored values record (`LEAD`), or None."""
    lead = values.get(LEAD)
    return lead if isinstance(lead, str) and lead else None


def proven(comms: Any, env: Mapping[str, str]) -> str | None:
    """The qualified name of the agent in whose session the process with `env` runs, as
    comms' claim holder proves it (`caller_identity`); None without comms, from a comms
    without the call, for a process in no agent's session, and for a call that raises."""
    call = getattr(comms, "caller_identity", None) if comms is not None else None
    if not callable(call):
        return None
    try:
        name = call(dict(env))
    except Exception:  # noqa: BLE001 -- a name that can't be proven is no lead
        return None
    return name if isinstance(name, str) and name else None


def notified(comms: Any, name: object, identity: str | None,
             scope: str | None = None) -> tuple[str | None, str | None]:
    """A queued run's notified `name` as its lead: `(name, None)` for a comms name that
    is not the run's own (`identity` in `scope`, as comms qualifies both); `(None, ITSELF)`
    for the run's own; `(None, NOT_A_NAME)` for a text of no comms name's form; and
    `(None, None)` for no name. The watch's `safety_recipients` reads the same answer."""
    from . import notices

    text = str(name or "").strip()
    if not text:
        return None, None
    if identity and not notices.without_identity(comms, [text], identity, scope):
        return None, ITSELF
    if not comms_name(comms, text):
        return None, NOT_A_NAME
    return text, None


def comms_name(comms: Any, name: str) -> bool:
    """Whether `name` is of comms' form (`split_tag`, `NAME_RE`); any name is, where
    comms gives no form."""
    split, pattern = getattr(comms, "split_tag", None), getattr(comms, "NAME_RE", None)
    if split is None or pattern is None:
        return True
    try:
        bare, scope = split(name)
        return bool(pattern.match(bare)) and (scope is None or bool(pattern.match(scope)))
    except Exception:  # noqa: BLE001 -- a form that can't be read: the name as given
        return True


def _comms(comms: Any) -> Any:
    if comms is not LOOK:
        return comms
    from . import presets

    try:
        return presets.comms_api()
    except Exception:  # noqa: BLE001 -- a comms that can't be read gives no lead
        return None


__all__ = [
    # keep-sorted start
    "ITSELF",
    "LEAD",
    "LOOK",
    "NOT_A_NAME",
    "comms_name",
    "find",
    "notified",
    "proven",
    "recorded",
    # keep-sorted end
]

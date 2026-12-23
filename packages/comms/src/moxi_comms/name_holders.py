"""The names that belong to a holder: the connector's, and each seat's.

**The connector's names**: `[connector] identity` and `identities`, and the app names
(`ConnectorConfig.name_set`), global names that only a binding of adapter kind
`connector` binds while the connector module is installed, an app name also before its
app signs in, since the asks gate counts a message from any of them as a person's. The
daemon reads the names at each bind (`Daemon._register`); `api.identity_state` reads
them at each question. Nothing is held without the connector module, and a question this
module can't answer holds nothing: the caller treats a failure here as no held names.

**A seat's name**: the `identity` of a seat preset in the launcher's presets. At a bind
that names one, the launcher says which name the bind's launch took (`seat_name`, read
through `moxi.modules.load`). A launch that took another name, or none, is refused; a
bind whose launch can't be shown binds, and its binding keeps a `SeatMark` saying why.
A question the launcher can't answer, or no launcher, refuses nothing.

Small functions over what they are given, so a test can call them without a daemon.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from moxi import modules
from moxi.config import ConfigError
from moxi.store import StoreError

from .roster_view import SEAT_MARK
from .scoping import GLOBAL, qualify

log = logging.getLogger("comms.name_holders")

#: The module whose installation holds the connector's names.
CONNECTOR_MODULE = "connector"

#: The words of a refused bind, formatted with the qualified name.
HELD_BIND = ("{q} is held for the connector ([connector] in comms' config, or a chat "
             "app's name): only the connector binds it. Pick another name.")


def connector_installed() -> bool:
    """Whether the connector module is installed: `moxi.modules.announced` answers any
    state but absent, so an installed module that can't load counts. `announced` imports
    no API module and keeps its answer for the process's life."""
    return modules.announced(CONNECTOR_MODULE).state != modules.ABSENT


def held_names(settings, *, installed: bool) -> frozenset:
    """The qualified names held for the connector under comms' settings `settings` (a
    `config.CommsConfig`): every name comms acts for, as global names, while `installed`;
    none otherwise."""
    if not installed:
        return frozenset()
    return frozenset(qualify(name, GLOBAL) for name in settings.connector.name_set)


def is_held(qualified: str, held: frozenset) -> bool:
    """Whether the qualified name `qualified` is one of `held`. A name in a scope other
    than the global one is another name, never held."""
    return qualified in held


def bind_refusal(qualified: str) -> str:
    """The one line a refused bind of the held name `qualified` says."""
    return HELD_BIND.format(q=qualified)


# ------------------------------------------------------------------------ seats' names

#: The launcher's interface whose API answers `seat_name`.
LAUNCHER_INTERFACE = 10

#: What `seat_name` says of the launch asked about (`SeatName.launched_as`).
SAME, OTHER, UNLAUNCHED, UNKNOWN = "same", "other", "unlaunched", "unknown"

#: The words of a bind refused because its launch took another name, or none: formatted
#: with the qualified name, the first seat that takes it, and `launched`.
SEAT_BIND = ("{q} is the name of seat {seat}, and this session was launched {launched}. "
             "Start the seat with: moxi launcher run --seat {seat}")

#: Why a seat's name is bound with no launch that shows it is the seat's.
#: The session's environment carries no launch.
BY_HAND = "started outside the launcher"
#: The bind named no launch: an older wrapper, or one that couldn't load the launcher.
NO_LAUNCH = "its wrapper sent no launch; relaunch it"
#: The launch log has no launch with the bind's request id.
NOT_LOGGED = "its launch is not in the launch log"
#: The launch log couldn't be read: held past the wait, or written by a newer launcher.
LOG_UNREAD = "its launch log could not be read"


@dataclass(frozen=True)
class SeatMark:
    """Why a binding of seat `seat`'s name has no launch that shows it is the seat's."""

    seat: str
    reason: str

    @property
    def text(self) -> str:
        """The mark as the agent list prints it."""
        return SEAT_MARK.format(seat=self.seat, reason=self.reason)

    def as_dict(self) -> dict:
        """The mark as the daemon's `agents` answer carries it: `seat` and `reason`."""
        return {"seat": self.seat, "reason": self.reason}


def mark_of(value) -> SeatMark | None:
    """The `SeatMark` an `agents` answer's `seat_mark` holds, or None when it holds none
    (an older daemon sends no such key)."""
    if not isinstance(value, dict):
        return None
    seat, reason = value.get("seat"), value.get("reason")
    if not isinstance(seat, str) or not seat or not isinstance(reason, str) or not reason:
        return None
    return SeatMark(seat, reason)


@dataclass(frozen=True)
class SeatAnswer:
    """What a bind of a name gets from the seat question: `refusal`, the line it is
    refused with, or `mark`, the mark its binding keeps. Both None: it binds as before."""

    refusal: str | None = None
    mark: SeatMark | None = None


#: The answer for a name no seat takes, or one the launcher can't be asked about.
PLAIN = SeatAnswer()


def seat_refusal(qualified: str, seat: str, launched_name: str | None) -> str:
    """The one line a bind of seat `seat`'s name `qualified` is refused with, when its
    launch took the name `launched_name` (None: no name)."""
    launched = f"as {launched_name}" if launched_name else "with no comms name"
    return SEAT_BIND.format(q=qualified, seat=seat, launched=launched)


def seat_answer(name: str, scope: str, launch, *, load=None) -> SeatAnswer:
    """The seat question for a bind of `name` in `scope` whose frame named `launch`: the
    launcher's request id, "" for none, or None when the bind named nothing.

    The launcher is loaded at `LAUNCHER_INTERFACE` (`load` stands in for
    `moxi.modules.load`). No launcher, an older one, and a read that fails give `PLAIN`,
    with one log line for a failure; a log that can't be read for a name the presets
    show is a seat's gives a mark."""
    load = modules.load if load is None else load
    try:
        found = load("launcher", interface=LAUNCHER_INTERFACE)
    except Exception as exc:  # noqa: BLE001 - a failure here never refuses a bind
        log.warning("the launcher can't be loaded at the bind of %s: %s", qualify(name, scope),
                    exc)
        return PLAIN
    ask = getattr(found.api, "seat_name", None)
    if found.state != modules.PRESENT or not callable(ask):
        return PLAIN
    request_id = launch if isinstance(launch, str) else None
    try:
        answer = ask(name, scope, request_id or None)
    except StoreError as exc:
        # Raised only once the presets show a seat takes the name: the seats come again
        # from a question that opens no launch log.
        log.warning("the launch log can't be read at the bind of %s: %s", qualify(name, scope),
                    exc)
        try:
            answer = ask(name, scope, None)
        except Exception as again_exc:  # noqa: BLE001 - a failure here never refuses a bind
            log.warning("the launcher's presets can't be read at the bind of %s: %s",
                        qualify(name, scope), again_exc)
            return PLAIN
        if answer is None or not answer.seats:
            return PLAIN
        return SeatAnswer(mark=SeatMark(answer.seats[0], LOG_UNREAD))
    except ConfigError as exc:
        log.warning("the launcher's presets can't be read at the bind of %s: %s",
                    qualify(name, scope), exc)
        return PLAIN
    except Exception as exc:  # noqa: BLE001 - a failure here never refuses a bind
        log.warning("the launcher couldn't say whose name %s is: %s", qualify(name, scope), exc)
        return PLAIN
    if answer is None or not answer.seats:
        return PLAIN
    seat = answer.seats[0]
    if answer.launched_as == OTHER:
        return SeatAnswer(refusal=seat_refusal(qualify(name, scope), seat,
                                               answer.launched_name))
    if answer.launched_as == UNLAUNCHED:
        return SeatAnswer(mark=SeatMark(seat, NO_LAUNCH if request_id is None else BY_HAND))
    if answer.launched_as == UNKNOWN:
        return SeatAnswer(mark=SeatMark(seat, NOT_LOGGED))
    return PLAIN

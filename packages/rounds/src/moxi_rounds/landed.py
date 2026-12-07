"""The Landed line: one mail per finish that puts a stage's build on its target.

`Landed: <round> <stage> is on <target> (<commit>, batch <id>).` goes to the comms names
the build's project lists in `landed_to` (`defaults.landed_to`, a project's own table
overriding it), less any name another notice telling that same landing already reaches.
`, batch <id>` appears only for a lander's landing. `<commit>` is the landing: the merge
a finish made or found on the target, or the lander's merge of that member.

Two callers send it, each once its finish is on record:

- a plain `moxi rounds finish` (`finishing.finish`), after it records `finish.done`
  with a merge action `ok` or `found`, to every `landed_to` name;
- the lander, after a landed member's end (`batching`), to the `landed_to` names its
  own notice of that member's end did not reach; a resumed landing sends it again for
  each member already recorded landed, so a pass that died before the send sends it.

It goes through comms' teller under the key `("landed", <round>, <stage>, <tip>)`, the
tip `finish.done` records, so a finish run again, or a lander pass that dies after the
send, sends no second; the round notice timer (`notice_timer`) retries a send comms
couldn't take. With `landed_to` empty, or no name left, nothing is loaded or sent. With
no comms installed nothing is sent, and the finish's own record stands.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from . import settings as own
from . import telling
from .errors import UnfencedTest

#: The first segment of every Landed line's teller key.
KEY = "landed"
#: The setting naming who gets the Landed line.
SETTING = "landed_to"


def names(settings, repo: str) -> list[str]:
    """The comms names the project `repo` sends its Landed line to, in order, each once."""
    return list(dict.fromkeys(str(one) for one in own.build_setting(settings, repo,
                                                                      SETTING) if one))


def text(name: str, stage: str, *, target: str, commit: str,
         batch: str | None = None) -> str:
    """The Landed line of `name`'s `stage`, on `target` at `commit`, from `batch` when a
    lander landed it."""
    where = commit[:12] + (f", batch {batch}" if batch else "")
    return f"Landed: {name} {stage} is on {target} ({where})."


def key(name: str, stage: str, tip: str) -> tuple[str, str, str, str]:
    """The teller key of the Landed line of the finish of `name`'s `stage` at `tip`."""
    return (KEY, name, stage, tip)


def tell(name: str, stage: str, tip: str, *, target: str, commit: str,
         to: Iterable[str], batch: str | None = None, comms: Any = telling.LOAD,
         say: Callable[[str], None] = print) -> Any | None:
    """Send the Landed line of the finish of `name`'s `stage` at `tip` to the names
    `to`, once per finish, and return comms' record of it. None when `to` is empty,
    comms is not installed, or the send could not be recorded (`say` says why); a
    finish stands whatever happens here."""
    recipients = list(dict.fromkeys(one for one in to if one))
    if not recipients:
        return None
    api = telling.comms_api() if comms is telling.LOAD else comms
    if api is None:
        say(f"comms is not installed, so the Landed line of {name} {stage} was not sent")
        return None
    try:
        return api.tell(telling.MODULE, telling.SENDER, key(name, stage, tip), recipients,
                        text(name, stage, target=target, commit=commit, batch=batch),
                        split=True, retry_reserved=True,
                        fields={"round_name": name, "stage": stage, "tip": tip})
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001  (the finish stands; the line is said unsent)
        say(f"the Landed line of {name} {stage} could not be sent: {exc}")
        return None


def retry(comms: Any) -> tuple:
    """Try again each Landed line comms couldn't take yet, within the teller's bound;
    what comms gives back, empty with no comms."""
    if comms is None:
        return ()
    return tuple(comms.retry_told(telling.MODULE, prefix=(KEY,)))


__all__ = ["KEY", "SETTING", "key", "names", "retry", "tell", "text"]

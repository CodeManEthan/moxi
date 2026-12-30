"""Stand-in `start` rows and start previews for the start count's tests.

Each module name has a `start` row (`answer_<name>`) that answers what `ANSWERS[name]`
holds, and the count's tests make previews that give the same texts as `StartPart`s.
`CALLS` records every row call, so a test can tell that the count called none.
"""

from __future__ import annotations

#: What each module's `start` row answers: text, a `KeptText`, a list of both, or None.
ANSWERS: dict[str, object] = {}
#: The names of the rows called, in order.
CALLS: list[str] = []


def _answer(name: str, event):
    CALLS.append(name)
    return ANSWERS.get(name)


def answer_alpha(event):
    return _answer("alpha", event)


def answer_beta(event):
    return _answer("beta", event)


def answer_gamma(event):
    return _answer("gamma", event)


def answer_delta(event):
    return _answer("delta", event)


def answer_raises(event):
    CALLS.append("raises")
    raise RuntimeError("a start row that raises")


def answer_slow(event):
    import time

    CALLS.append("slow")
    time.sleep(1.0)
    return ANSWERS.get("slow")

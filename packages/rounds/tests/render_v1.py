"""The `render.ran` contract of the rounds that took one half alone, kept as it shipped:
the fields it declared and the rules its readers read a run by. A test reads a run the
current code records through these, unchanged, as that rounds would."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

#: The fields that rounds declared for `render.ran`.
FIELDS = ("stage", "shot_at", "argv", "tip", "exit_code", "folder", "pages", "missing",
          "problems")
REQUIRED = ("stage", "shot_at", "tip")


def made_set(event: Mapping) -> bool:
    """That rounds' rule: the run took a set."""
    return (event.get("exit_code") == 0 and not event.get("problems")
            and event.get("pages") is not None)


def is_empty_set(event: Mapping) -> bool:
    """That rounds' rule: an empty set at the tip, the last render verdict there."""
    return (event.get("shot_at") == "tip" and event.get("exit_code") == 0
            and event.get("pages") == 0 and not event.get("missing")
            and not event.get("problems") and bool(event.get("tip")))


def waits_for_judge(runs: Sequence[Mapping], verdict_n: int | None) -> bool:
    """That rounds' log-only rule with no render finding open: the newest run at the tip
    that holds pages is newer than the newest render verdict, at line `verdict_n`."""
    shot = [event for event in runs if event.get("shot_at") == "tip" and event.get("pages")]
    return bool(shot) and (verdict_n is None or shot[-1]["n"] > verdict_n)

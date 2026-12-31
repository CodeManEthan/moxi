"""A build the merge queue's lander landed is closed in usage once the lander has let go
of the finish lock, and its close and result are saved there."""

from __future__ import annotations

from test_queue_batch import (configure, fake, lander_pass, no_lander_process,  # noqa: F401
                              ready, repo)

from moxi_rounds import build_usage, finish_lock
from moxi_rounds import settings as own

ROUND = "proj-a/a-round"
GROUP = "proj-a/a-round:B1"


def test_a_landing_by_the_lander_closes_its_group_with_the_finish_lock_let_go(  # noqa: F811
        repo, ready, lander_pass, monkeypatch):
    ready()
    usage = build_usage.usage_api()
    held = []
    real = build_usage.after_landing

    def after(name, stage, **given):
        held.append(finish_lock.found(
            repo.root, finish_lock.ref_of(own.load(), "proj-a", "main")))
        return real(name, stage, launcher=None, **given)

    monkeypatch.setattr(build_usage, "after_landing", after)

    lander_pass()
    lander_pass()

    assert held and set(held) == {None}
    (record,) = usage.group_records(GROUP)
    assert not record.opening.is_open
    assert record.opening.outcome == usage.GROUP_FINISHED
    assert record.result is not None and record.guess is not None

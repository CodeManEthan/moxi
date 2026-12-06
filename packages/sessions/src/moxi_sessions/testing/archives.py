"""How sessions tests archive folders, held by a test for the length of a block.

Another module's test reaches these through `moxi_sessions.api.testing`, as it reaches
every name sessions offers, and swaps nothing inside sessions itself.

* `archive_tests(...)`: within the block, sessions tests each archive folder as asked:
  never answering, keeping each answer for `keep_s`, telling `on_test` each folder whose
  test starts, or taking an answer from `stand_in`. Everything is put back at the end.
* `forget_archive_answers()`: forget every answer this process kept, so the next call
  tests each folder again.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from moxi.archives import NEVER_ANSWERS, held_tests


def forget_archive_answers() -> None:
    """Forget every archive folder's answer this process kept."""
    from .. import archives

    archives.forget()


@contextmanager
def archive_tests(*, never_answer: bool = False, keep_s: float | None = None,
                  on_test: Callable[[str], Any] | None = None,
                  stand_in: Callable[..., Any] | None = None) -> Iterator[None]:
    """Hold how sessions tests archive folders until the block ends.

    * `never_answer`: each folder's test sleeps past any wait, so every folder tested is
      offline with "no answer within ...".
    * `keep_s`: how long this process keeps a folder's answer (0 keeps none).
    * `on_test(archive_dir)`: called for each folder as its test starts.
    * `stand_in(archive_dir, fresh=...)`: asked first for each folder a call wants an
      answer for, with the call's `fresh`; an `ArchiveAnswer` it returns is that folder's
      answer, untested and not kept, and None lets the folder be tested. It may change
      the folder before returning None, as an unmount would. It reaches the API's
      `archive_answers` and every answer sessions asks for: its listings and finds, and
      its setup, doctor and CLI too.

    The answer test is the core's, so this holds the core's test (`moxi.archives.held_tests`)
    and points the API's `archive_answers` at sessions' own for the block. Kept answers
    are forgotten when the block starts and when it ends.
    """
    from .. import api, archives

    api_had = vars(api).get("archive_answers")
    try:
        with held_tests(never_answer=never_answer, keep_s=keep_s, on_test=on_test,
                        stand_in=stand_in):
            api.archive_answers = archives.archive_answers
            yield
    finally:
        if api_had is None:
            vars(api).pop("archive_answers", None)
        else:
            api.archive_answers = api_had


__all__ = ["NEVER_ANSWERS", "archive_tests", "forget_archive_answers"]

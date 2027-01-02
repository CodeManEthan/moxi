"""The usual usage the Rounds page shows, asked of usage beside the board's gather.

For people only: what is made here goes into the board alone, the value of the page's
own route (`pagehandlers.rounds`). It is in no listing, no JSON of `moxi rounds show`, no
read API and no connector answer, and the board's other ways out (`pagehandlers.feed_of`,
the name route) leave it out.

**What is asked** (`Wanted`): the repos of the stages on the board's open rounds, each
open build, by its round, stage, repo and commission time, and each landed build the
page shows (`landed_of`): those among the builds last acted on, and the newest build of
each stage of an open round, by the same and the line of its commission. A closed round
off the strip is not asked for.
**What is given** (`gathered`), each as words (`text`) and their longer form (`title`),
never usage's internal size:

- `usual_usage`, by repo: the repo's usual usage range as it stands today, in points of
  each account's week (`build_usage.range_words`) and what it rests on
  (`build_usage.rests_on`);
- `build_usage`, by the build's group (`build_usage.group`): the range saved as the open
  build's guess at its commission (`build_usage.usual_words`), or `NO_GUESS` where usage
  holds none: the opening of its group made at its commission's time, the time its
  line's commission cell carries, found as `moxi rounds show` finds it
  (`build_usage.record_at`);
- `landed_usage`, by the landed build's key (`landed_key`): how it held against the
  guess saved at its own commission, with its figures (`build_usage.landed_words`),
  found as an open build's is; none where usage holds no result for it.

One gather of the answer makes 1 call to usage for the accounts' weekly rates, 1 for
the ranges of each repo of the board's stages and open builds (`usual_ranges`), and 1
for the openings of each repo of its open and landed builds (`repo_records`), read once
for both: each a read of usage's store. With 200 open builds in 15 repos and the
recent builds and the open rounds' landed ones among them, 31 calls, however many
builds; a repo with landed builds alone adds 1. A repo whose openings can't be read
keeps its range's words.

**The asker** (`Asker`), which the board keeps, never makes the board wait and holds no
lock of rounds while usage is asked: `take` answers at once from the last answer kept,
cut to what is wanted now, and starts a new one in a thread of its own when the last is
older than `REFRESH_S` seconds or was made for less than is wanted, one at a time. When
it is done and differs from what was last taken, it is `moved` until the next `take` and
`on_new` is called, so the board is gathered again with it. A repo whose read fails is left out of that answer; with usage
missing, older or failing, the answer is empty and the page shows no usage words.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from . import build_usage, steps
from .errors import UnfencedTest

#: How old an answer may be before `take` asks usage again, in seconds.
REFRESH_S = 60.0

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Wanted:
    """What the board asks of usage: the `repos` of the stages on it, and its open
    `builds`, each `(round, stage, repo, opened_at)`, `opened_at` its commission's time
    in seconds since the epoch, or None where its line gives none."""

    repos: frozenset[str] = frozenset()
    builds: frozenset[tuple[str, str, str, float | None]] = frozenset()
    #: The landed builds, each `(round, stage, repo, opened_at, line)`, `line` the line
    #: of its commission in its round's log.
    landed: frozenset[tuple[str, str, str, float | None, int]] = frozenset()

    def within(self, other: Wanted) -> bool:
        """Whether everything this asks for is asked for by `other` too."""
        return (self.repos <= other.repos and self.builds <= other.builds
                and self.landed <= other.landed)


@dataclass(frozen=True)
class Answer:
    """What usage gave for `wanted`: `repos` by repo, `builds` by group and `landed` by
    landed build (`landed_key`), each `{text, title}`."""

    wanted: Wanted = field(default_factory=Wanted)
    repos: dict = field(default_factory=dict)
    builds: dict = field(default_factory=dict)
    landed: dict = field(default_factory=dict)

    def board(self, wanted: Wanted) -> dict:
        """The board's three keys from this answer, cut to what `wanted` asks for."""
        groups = {build_usage.group(name, stage)
                  for name, stage, _repo, _at in wanted.builds}
        keys = {landed_key(name, stage, line)
                for name, stage, _repo, _at, line in wanted.landed}
        return {"usual_usage": {repo: dict(one) for repo, one in self.repos.items()
                                if repo in wanted.repos},
                "build_usage": {key: dict(one) for key, one in self.builds.items()
                                if key in groups},
                "landed_usage": {key: dict(one) for key, one in self.landed.items()
                                 if key in keys}}


def landed_key(name: str, stage: str, line: int) -> str:
    """The key of a landed build in the board's `landed_usage`: `<round>:<stage>:<line>`,
    `line` the line of its commission, which tells two builds of one stage apart."""
    return f"{build_usage.group(name, stage)}:{line}"


def landed_of(recent: Iterable[Mapping], entries: Iterable, *,
              shown: Iterable[str] = ()) -> tuple:
    """The landed builds the page shows, each `(round, stage, repo, opened_at, line)`:
    those among the board's `recent` builds, and the newest build of each stage of the
    rounds named `shown` (the board's open rounds, whose page draws each stage's line),
    where it landed, however long ago it was acted on; from the strip `entries`
    (`board.strip_entries`), which hold each landed build's repo and commission time."""
    held = {}
    newest: dict[tuple, tuple] = {}
    shown = set(shown)
    for _when, entry, _build_id in entries:
        place = (entry.get("round"), entry.get("build"))
        landed = entry.get("landed")
        if isinstance(landed, Mapping):
            held[place] = landed
        if entry.get("round") in shown and isinstance(entry.get("build"), int):
            stage = (entry.get("round"), entry.get("stage"))
            if stage not in newest or entry["build"] > newest[stage][1]:
                newest[stage] = place
    made = []
    seen = set()
    for one in [*recent, *({"round": name, "stage": stage, "build": line}
                           for (_, stage), (name, line) in sorted(
                               newest.items(), key=lambda item: item[1]))]:
        place = (one.get("round"), one.get("build"))
        landed = held.get(place)
        repo = None if landed is None else landed.get("repo")
        if place in seen or not (isinstance(repo, str) and repo
                                 and isinstance(one.get("stage"), str)
                                 and isinstance(one.get("build"), int)):
            continue
        seen.add(place)
        made.append((one["round"], one["stage"], repo,
                     build_usage.epoch(landed.get("commissioned_at")), one["build"]))
    return tuple(made)


def wanted_of(rounds: Iterable[dict], builds: Iterable[tuple[str, str, str]],
              columns: Sequence[Mapping], landed: Iterable[tuple] = ()) -> Wanted:
    """What the board asks of usage: the repo of each line of the board's `rounds`
    with a stage, its open `builds`, each `(round, stage, repo)`, with the time of
    its commission its line's commission cell carries (`columns` being the board's), and
    its `landed` builds as `landed_of` gives them."""
    rounds = list(rounds)
    repos = {line.get("repo") for one in rounds for line in one.get("lines", ())
             if line.get("stage")}
    place = next((at for at, column in enumerate(columns)
                  if column.get("id") == steps.COMMISSION), None)
    commissioned: dict[tuple[str, str], float | None] = {}
    for one in rounds:
        for line in one.get("lines", ()):
            cells = line.get("cells") or ()
            cell = cells[place] if place is not None and place < len(cells) else None
            if line.get("stage") and isinstance(cell, Mapping):
                commissioned[(one.get("name"), line["stage"])] = build_usage.epoch(
                    cell.get("done_at"))
    found = frozenset((*one, commissioned.get((one[0], one[1]))) for one in builds
                      if all(isinstance(part, str) and part for part in one))
    return Wanted(repos=frozenset(repo for repo in repos if isinstance(repo, str) and repo),
                  builds=found, landed=frozenset(landed))


def _words(text: str, title: str) -> dict:
    return {"text": text, "title": title}


def gathered(wanted: Wanted, *, usage) -> Answer:
    """What usage gives for `wanted` (the module doc gives what), `usage` being its API.
    A repo whose read fails is left out. Raises where the accounts' rates can't be
    read."""
    rates = usage.week_rates()
    by_repo: dict[str, list[tuple[str, str, float | None]]] = {}
    for name, stage, repo, opened_at in wanted.builds:
        by_repo.setdefault(repo, []).append((name, stage, opened_at))
    landed_by_repo: dict[str, list[tuple[str, str, float | None, int]]] = {}
    for name, stage, repo, opened_at, line in wanted.landed:
        landed_by_repo.setdefault(repo, []).append((name, stage, opened_at, line))
    repos: dict[str, dict] = {}
    builds: dict[str, dict] = {}
    landed: dict[str, dict] = {}
    for repo in sorted(wanted.repos | set(by_repo) | set(landed_by_repo)):
        try:
            ranges = (usage.usual_ranges(repo, parts=build_usage.BUILDING)
                      if repo in wanted.repos or repo in by_repo else None)
            if repo in wanted.repos:
                repos[repo] = _words(
                    build_usage.range_words(ranges.whole, ranges, rates, usage=usage,
                                            landed=ranges.landed),
                    build_usage.rests_on(ranges.whole, ranges.landed))
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- a repo usage can't read is left out
            _log.debug("usage gave no usual usage for %s: %s", repo, exc)
            continue
        # The repo's range stands once made: a failing read of its openings leaves out
        # its builds' words alone.
        try:
            records = (usage.repo_records(repo)
                       if repo in by_repo or repo in landed_by_repo else ())
            for name, stage, opened_at in sorted(by_repo.get(repo, ()),
                                                 key=lambda one: one[:2]):
                key = build_usage.group(name, stage)
                record = build_usage.record_at(records, key, opened_at)
                guess = None if record is None else record.guess
                builds[key] = _words(
                    build_usage.usual_words(record, ranges, rates, usage=usage),
                    "" if guess is None else build_usage.rests_on(guess.whole,
                                                                  guess.landed))
            for name, stage, opened_at, line in landed_by_repo.get(repo, ()):
                words = build_usage.landed_words(
                    build_usage.record_at(records, build_usage.group(name, stage),
                                          opened_at), rates, usage=usage)
                if words is not None:
                    landed[landed_key(name, stage, line)] = _words(*words)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- a repo usage can't read is left out
            _log.debug("usage gave no builds' usage for %s: %s", repo, exc)
    return Answer(wanted=wanted, repos=repos, builds=builds, landed=landed)


class Asker:
    """The board's asker of usage (the module doc gives the rule). `usage` gives usage's
    API or None (`build_usage.usage_api`); `on_new` is called, in the asker's thread,
    when an answer differs from what was last taken."""

    def __init__(self, *, usage: Callable[[], object] = build_usage.usage_api,
                 on_new: Callable[[], None] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.usage = usage
        self.on_new = on_new
        self.clock = clock
        self.lock = threading.Lock()
        self.answer: Answer | None = None
        self.made_at: float | None = None
        self.running: threading.Thread | None = None
        self.taken: dict | None = None
        #: Whether an answer that differs from what was last taken came since.
        self.moved = False
        self.refused: UnfencedTest | None = None

    def take(self, wanted: Wanted) -> dict:
        """The board's three keys for `wanted` from the last answer, at once; a new
        answer is asked for when it is due. Raises the test fence's refusal an earlier
        answer met."""
        with self.lock:
            if self.refused is not None:
                refused, self.refused = self.refused, None
                raise refused
            answer = self.answer
            due = (answer is None or self.made_at is None
                   or self.clock() - self.made_at >= REFRESH_S
                   or not wanted.within(answer.wanted))
            if due and self.running is None:
                self.running = threading.Thread(target=self._ask, args=(wanted,),
                                                daemon=True, name="rounds page usage")
                self.running.start()
            made = (answer or Answer()).board(wanted)
            self.taken, self.moved = made, False
            return made

    def wait(self, timeout_s: float | None = None) -> bool:
        """Wait for the answer being made, if one is; whether none is being made
        afterwards."""
        running = self.running
        if running is not None:
            running.join(timeout_s)
        return self.running is None

    def _answer(self, wanted: Wanted) -> Answer:
        """usage's answer for `wanted`; an empty one where usage is missing, older or
        fails."""
        try:
            api = self.usage()
            return Answer(wanted=wanted) if api is None else gathered(wanted, usage=api)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- the page shows no usage words
            _log.debug("asking usage for the page failed: %s", exc)
            return Answer(wanted=wanted)

    def _ask(self, wanted: Wanted) -> None:
        """Make the answer for `wanted` and keep it; the test fence's refusal is kept
        for the next `take` and ends the thread."""
        try:
            answer = self._answer(wanted)
        except UnfencedTest as exc:
            with self.lock:
                self.answer, self.made_at = Answer(wanted=wanted), self.clock()
                self.refused, self.running = exc, None
            raise
        with self.lock:
            self.answer, self.made_at = answer, self.clock()
            moved = answer.board(wanted) != self.taken
            self.moved = self.moved or moved
            self.running = None
        if moved and self.on_new is not None:
            self.on_new()


__all__ = [
    # keep-sorted start
    "Answer",
    "Asker",
    "REFRESH_S",
    "Wanted",
    "gathered",
    "landed_key",
    "landed_of",
    "wanted_of",
    # keep-sorted end
]

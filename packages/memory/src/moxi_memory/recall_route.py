"""The route a recall's rounds take to its fork: Claude Code's subagent route through
turns' `fork`, or a chat recall's headless route.

`Subagent` asks the session's turns endpoint for a `fork` with the brief as its first
round and a `fork.continue` for each later one, each with its ref, `keep` and the
round's bound as `round_timeout_s`; turns starts the fork inside the session, and the
harness brings each round's answer back to the main agent itself. The child reads the
fork's id from the round's start and the round's end from its delivery, and acks each
settled round's ref through turns' client, which reaches turns' state folder when the
endpoint is gone.

`Headless` is a chat recall's route: each round a launcher headless launch of the
recall's own agent through the launcher's interface 4, under the read-only fence
(`moxi_memory.recall_fence.request`, stamped as the recall's fork), the first round a
fresh launch with the session id memory minted, each later one a headless resume of that
session (`continue_headless`). Each round's request id is minted and handed to the
caller (`on_request`, which writes it on the line) before the round is launched. A
round's end is read once its process has exited, from the last `result` object of its
run log: its text is the answer and its `total_cost_usd` the round's cost
(`round_fields`); no result, or an error result, is `Lost` (`gone`). Past the round's
bound the route ends the launch's process tree (`end_headless`) and answers `Lost`
(`gone`). No turns endpoint keeps a headless round's end, so `ack` does nothing, and a
taker reads an unsettled round's end from the run log its line's `request` names
(`read_end`), leaving the line while that launch still runs. `exit` ends the current
round's launch through `end_headless`.

`for_recall(recall)` gives the route the recall's record names (or its log line, for a
record already swept): `Headless` for `headless` (a taker's, built from the line), and
`Subagent` otherwise.

Standard library at import; turns' client is imported at use.
"""

from __future__ import annotations

import time
from typing import Any

from .recall_start import HEADLESS, SUBAGENT

#: The module name memory asks turns as.
BY = "memory"
#: How often the headless route looks whether a round's process has exited, in seconds.
HEADLESS_POLL_S = 0.2


class _Known:
    """A round turns never took, with the end it reads as."""

    def __init__(self, value: Any):
        self.value = value
        self.id = None


class Subagent:
    """Claude Code's subagent route for one session's recall."""

    name = SUBAGENT

    def __init__(self, session_id: str):
        self.session_id = session_id
        self._session_obj = None
        self._bound_s: float | None = None

    @property
    def turns_session(self) -> str:
        return self.session_id

    def _find(self):
        import moxi_turns as client

        if self._session_obj is None:
            self._session_obj = client.find(session_id=self.session_id)
        return self._session_obj

    def _gone(self, why: str) -> _Known:
        from moxi_turns import Lost

        return _Known(Lost(f"gone: {why}"))

    def _turns_bound(self, round_timeout_s: float) -> float:
        """The round bound turns is given for a round memory bounds at `round_timeout_s`."""
        return round_timeout_s

    def first(self, text: str, *, ref: str, round_timeout_s: float):
        self._bound_s = round_timeout_s
        try:
            session_obj = self._find()
            if session_obj is None:
                return self._gone("no live turns endpoint for the session")
            return session_obj.fork(text, by=BY, ref=ref, keep=True,
                                    round_timeout_s=self._turns_bound(round_timeout_s))
        except Exception as exc:  # noqa: BLE001 - a fork turns refused is a lost round
            from moxi_turns import Refused

            return _Known(Refused(f"denied: {exc}"))

    def next(self, prior, text: str, *, ref: str, round_timeout_s: float):
        self._bound_s = round_timeout_s
        delivery = getattr(prior, "id", None)
        if not delivery:
            return self._gone("the fork's earlier round has no delivery id")
        try:
            session_obj = self._find()
            if session_obj is None:
                return self._gone("no live turns endpoint for the session")
            return session_obj.fork_continue(
                delivery, text, ref=ref, keep=True,
                round_timeout_s=self._turns_bound(round_timeout_s))
        except Exception as exc:  # noqa: BLE001
            from moxi_turns import Refused

            return _Known(Refused(f"denied: {exc}"))

    def started(self, handle) -> str | None:
        from moxi_turns import Started

        if isinstance(handle, _Known):
            return None
        try:
            value = handle.wait_started(self._bound_s)
        except Exception:  # noqa: BLE001 - a start not read leaves the id unknown
            return None
        return value.agent_id if isinstance(value, Started) else None

    def ended(self, handle, timeout_s: float):
        if isinstance(handle, _Known):
            return handle.value
        return handle.wait_ended(timeout_s)

    def ack(self, ref: str) -> None:
        import moxi_turns as client

        client.ack(ref, session_id=self.session_id)

    def close(self) -> None:
        if self._session_obj is not None:
            self._session_obj.close()
            self._session_obj = None


class _Launched:
    """A headless round the launcher started: its request id, its process (None when
    it had exited before it was read) and its bound's deadline on the monotonic clock."""

    def __init__(self, request_id: str, root: Any, deadline: float):
        self.request_id = request_id
        self.root = root
        self.deadline = deadline


class Headless:
    """The headless route for one chat recall: each round a launcher headless launch of
    its own agent (the launcher's interface 4), the first fresh and each later one a
    headless resume of the same session, the answer read from the round's run log.

    `spec` is the recall's `recall_fence.Spec` with its minted session id (its brief and
    request id are each round's own); `on_request` is called with each round's minted
    request id before that round is launched, so the line names it first. A taker builds
    the route from the line alone (`session`, `request`), to read and end the round the
    line names."""

    name = HEADLESS

    def __init__(self, session_id: str, recall_id: str, *, spec: Any = None,
                 session: str | None = None, request: str | None = None,
                 on_request=None, launcher: Any = None, clock=time.monotonic,
                 sleep=time.sleep):
        self.session_id = session_id
        self.recall_id = recall_id
        self.spec = spec
        self.session = session or (spec.session_id if spec is not None else None)
        self.request = request
        self.on_request = on_request
        self._launcher = launcher
        self._clock = clock
        self._sleep = sleep
        self._fields: dict = {}

    @property
    def turns_session(self) -> str:
        return self.session_id

    def _api(self):
        if self._launcher is None:
            from . import links

            link = links.launcher_headless()
            if not link.ready:
                raise RuntimeError(link.reason or "launcher without interface 4")
            self._launcher = link.api
        return self._launcher

    def _mint(self) -> str:
        import uuid

        rid = str(uuid.uuid4())
        if self.on_request is not None:
            self.on_request(rid)
        self.request = rid
        self._fields = {"request": rid}
        return rid

    def _started(self, result, rid: str, round_timeout_s: float):
        from moxi import proc
        from moxi_turns import Lost

        pid = getattr(result, "pid", None)
        if pid is None:
            why = getattr(result, "reason", None) or getattr(result, "state", None)
            return _Known(Lost(f"gone: the launcher started no process ({why})"))
        return _Launched(rid, proc.identity(int(pid)), self._clock() + round_timeout_s)

    def first(self, text: str, *, ref: str, round_timeout_s: float):
        """Launch the recall's agent fresh, with `text` as its brief."""
        from dataclasses import replace

        from moxi_turns import Refused

        from . import recall_fence

        try:
            launcher = self._api()
            rid = self._mint()
            req = recall_fence.request(launcher, replace(self.spec, brief=text,
                                                         request_id=rid))
            result = launcher.launch(req)
        except Exception as exc:  # noqa: BLE001 - a launch the launcher refused is lost
            return _Known(Refused(f"denied: the launcher: {exc}"))
        return self._started(result, rid, round_timeout_s)

    def next(self, prior, text: str, *, ref: str, round_timeout_s: float):
        """Resume the agent's session headless with `text` as its prompt."""
        from moxi_turns import Refused

        from . import recall_fence

        if self.session is None:
            return self._gone("the recall has no headless session")
        try:
            launcher = self._api()
            rid = self._mint()
            result = launcher.continue_headless(self.session, text, request_id=rid,
                                                by=recall_fence.ACTOR)
        except Exception as exc:  # noqa: BLE001 - a resume the launcher refused is lost
            return _Known(Refused(f"denied: the launcher: {exc}"))
        return self._started(result, rid, round_timeout_s)

    def _gone(self, why: str) -> _Known:
        from moxi_turns import Lost

        return _Known(Lost(f"gone: {why}"))

    def started(self, handle) -> str | None:
        return None if isinstance(handle, _Known) else self.session

    def ended(self, handle, timeout_s: float):
        """The round's end: wait for its process to exit, at most its bound, and read
        the run log. Past the bound, end the launch's process tree and answer `Lost`."""
        from moxi import proc

        if isinstance(handle, _Known):
            return handle.value
        while handle.root is not None and proc.alive(handle.root):
            if self._clock() >= handle.deadline:
                self._api().end_headless(handle.request_id)
                return self._gone("the round's bound passed with no answer").value
            self._sleep(HEADLESS_POLL_S)
        return self._read(handle.request_id)

    def _read(self, request_id: str):
        """The end the run log of `request_id` holds: turns' `Ended` with the last
        `result` object's text (its cost kept for the round), else `Lost`."""
        from moxi_turns import Ended

        self._fields = {"request": request_id}
        try:
            text = self._api().run_log(request_id).read_bytes().decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001 - a run log not read gives no answer
            return self._gone(f"the run log can't be read: {exc}").value
        found = last_result(text)
        if found is None:
            return self._gone("the agent exited with no result").value
        cost = found.get("total_cost_usd")
        if isinstance(cost, (int, float)):
            self._fields = {**self._fields, "cost_usd": float(cost)}
        if found.get("is_error") or not isinstance(found.get("result"), str):
            why = found.get("subtype") or "an error"
            return self._gone(f"the agent ended with {why}").value
        return Ended(turn_id=None, outcome="completed", answer=found["result"])

    def round_fields(self) -> dict:
        """What the round just settled keeps on its entry: its request id and cost."""
        return dict(self._fields)

    def ack(self, ref: str) -> None:
        """Nothing: no turns endpoint keeps a headless round's end."""

    def read_end(self, ref: str):
        """A taker's read of the round the line names, without waiting: its end from the
        run log of the line's `request` once its launch no longer runs. Raises
        `TimeoutError` while it runs."""
        if self.request is None:
            return self._gone("the round was never launched").value
        try:
            live = {r.request_id for r in self._api().running()}
        except Exception:  # noqa: BLE001 - a launch log not read: left for the next taker
            raise TimeoutError("the launcher can't say whether the round runs") from None
        if self.request in live:
            raise TimeoutError("the round's agent still runs")
        return self._read(self.request)

    def read_start(self, ref: str):
        """A taker's read of the round's start: the agent's session, as turns' value."""
        from moxi_turns import Started

        if self.session is None:
            raise LookupError("the line names no headless session")
        return Started(turn_id=None, ref=ref, agent_id=self.session)

    def exit(self) -> str | None:
        """End the current round's launch through the launcher's `end_headless`, and
        return how it came out (`ended`, or `failed: <why>`); None when the recall
        launched nothing or its launch has already ended. Never raises."""
        if self.request is None:
            return None
        try:
            done = self._api().end_headless(self.request)
        except Exception as exc:  # noqa: BLE001 - a refusal is noted, never raised
            return f"failed: {exc}"
        outcome = str(getattr(done, "outcome", "") or "")
        if outcome == "gone":
            return None
        error = getattr(done, "error", "")
        return f"{outcome}: {error}" if error else outcome

    def close(self) -> None:
        pass


def last_result(text: str) -> dict | None:
    """The last JSON object of type `result` in a run log's text: one per line, or a
    list of them on one line."""
    import json

    found = None
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw.startswith(("{", "[")):
            continue
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        for one in item if isinstance(item, list) else [item]:
            if isinstance(one, dict) and one.get("type") == "result":
                found = one
    return found


def for_recall(recall) -> Subagent | Headless:
    """The route recall `recall`'s record names, else its log line. A headless route
    built here is a taker's: it reads and ends the round the line names."""
    record = getattr(recall, "record", None) or {}
    line = getattr(recall, "line", None) or {}
    name = record.get("route") or line.get("route")
    if name == HEADLESS:
        return Headless(recall.session_id, recall.recall_id,
                        session=line.get("headless_session")
                        or record.get("headless_session"),
                        request=line.get("request"))
    return Subagent(recall.session_id)


__all__ = ["BY", "HEADLESS_POLL_S", "Subagent", "Headless", "last_result", "for_recall"]

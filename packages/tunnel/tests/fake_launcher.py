"""The launcher's shared approval as tunnel calls it, in memory: one request per digest,
the states the launcher gives, and every call kept."""

from __future__ import annotations

from types import SimpleNamespace

from moxi_tunnel import asking


class FakeLauncher:
    """`door` says what an ask meets: `"ok"` (asked), `"none"` (no-door, no row),
    `"untold"` (no-door, a row kept untold), `"sending"` (another call is sending it) or
    an exception to raise. `limit` is `words_limit()`."""

    def __init__(self):
        self.door: object = "ok"
        self.limit = 4000
        self.requests: dict[str, dict] = {}
        self.calls: list[tuple] = []

    # -- what a test does ------------------------------------------------------------------

    def answer(self, rid: str, state: str) -> None:
        """The person's answer, or the launcher's state: `allowed`, `refused`, `expired`,
        `ended`."""
        self.requests[rid]["state"] = state

    def only(self) -> dict:
        (got,) = self.requests.values()
        return got

    # -- the launcher's calls --------------------------------------------------------------

    def words_limit(self) -> int:
        self.calls.append(("words_limit",))
        return self.limit

    def ask_approval(self, module, words, digest, command):
        self.calls.append(("ask", module, words, digest, tuple(command)))
        assert module == asking.ASKER and command[:2] == ("moxi", "tunnel")
        if isinstance(self.door, BaseException):
            raise self.door
        if self.door == "sending":
            return SimpleNamespace(id=None, outcome="no-door", state="unknown", later=True,
                                   lines=asking.SENDING_NOW)
        if self.door == "none":
            return SimpleNamespace(id=None, outcome="no-door", state="unknown", later=False,
                                   why="no door is set up", lines=("no-door: no door is set up",))
        for rid, row in self.requests.items():
            if row["digest"] == digest and row["state"] in ("asked", "untold", "allowed"):
                return SimpleNamespace(id=rid, outcome="again", state=row["state"],
                                       lines=(f"request {rid}: asked again",))
        rid = f"r{len(self.requests) + 1}"
        state = "untold" if self.door == "untold" else "asked"
        self.requests[rid] = {"words": words, "digest": digest, "state": state,
                              "command": tuple(command)}
        if state == "untold":
            return SimpleNamespace(id=rid, outcome="no-door", state="untold", later=True,
                                   why="comms is not installed",
                                   lines=("no-door: comms is not installed", "install it"))
        return SimpleNamespace(id=rid, outcome="asked", state="asked",
                               lines=(f"request {rid}: asked on the phone",))

    def read_approval(self, module, request):
        self.calls.append(("read", module, request))
        row = self.requests.get(request)
        if row is None:
            return SimpleNamespace(id=request, state="unknown", outcome="read", digest=None)
        return SimpleNamespace(id=request, state=row["state"], outcome="read",
                               digest=row["digest"])

    def use_approval(self, module, request, digest):
        self.calls.append(("use", module, request, digest))
        row = self.requests.get(request)
        if row is None:
            return SimpleNamespace(outcome="refused", stopped="unknown", state="unknown")
        if row["state"] != "allowed":
            return SimpleNamespace(outcome="refused", stopped=row["state"], state=row["state"])
        if row["digest"] != digest:
            return SimpleNamespace(outcome="refused", stopped="other-digest", state="allowed")
        row["state"] = "used"
        return SimpleNamespace(outcome="used", state="used")

    def free_approval(self, module, request):
        self.calls.append(("free", module, request))
        row = self.requests[request]
        assert row["state"] == "used"
        row["state"] = "allowed"
        return SimpleNamespace(outcome="freed", state="allowed")

    def end_approval(self, module, request, why):
        self.calls.append(("end", module, request, why))
        self.requests[request]["state"] = "ended"
        return SimpleNamespace(outcome="ended", state="ended")

    def named(self, call: str) -> list[tuple]:
        return [c for c in self.calls if c[0] == call]

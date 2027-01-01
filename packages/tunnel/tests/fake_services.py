"""A stand-in for services' read API (`moxi_services.api` at interface 1), as tunnel's
`own.services_api` loads it: the user's services by name, in memory."""

from __future__ import annotations

from typing import NamedTuple


class Runs(NamedTuple):
    command: str
    cwd: str | None


class Service(NamedTuple):
    id: str  # noqa: A003 -- services' own field name
    kind: str
    is_on: bool
    is_here: bool
    is_adopted: bool
    created: str
    runs: Runs


class ServicesError(Exception):
    def __init__(self, reason: str, fix: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.fix = fix


class FakeServices:
    """The services a test has added: `add` one, `drop` one, `fail` every read."""

    def __init__(self):
        self.rows: dict[str, Service] = {}
        self.error: ServicesError | None = None
        self.reads = 0
        self.count = 0
        #: Called on every read, with the name, before it answers.
        self.on_read = None

    def add(self, name: str, *, kind: str = "daemon", is_on: bool = True,
            is_here: bool = True, command: str = "npm run dev",
            cwd: str | None = "/home/you/app", created: str | None = None) -> Service:
        self.count += 1
        created = created or f"2026-12-31T00:00:{self.count:02d}.000000Z"
        row = Service(id=f"services/{name}", kind=kind, is_on=is_on, is_here=is_here,
                      is_adopted=False, created=created, runs=Runs(command, cwd))
        self.rows[name] = row
        return row

    def drop(self, name: str) -> None:
        self.rows.pop(name, None)

    def fail(self, reason: str = "services' store can't be read",
             fix: str = "moxi doctor services") -> None:
        self.error = ServicesError(reason, fix)

    def service(self, name: str):
        self.reads += 1
        name = name.removeprefix("services/")
        if self.on_read is not None:
            self.on_read(name)
        if self.error is not None:
            raise self.error
        return self.rows.get(name)

"""The machines record in a test's own Moxi home, for the tests of rounds' lanes: a lane
is a machine of the record, so each lane test records its machine first."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path


class MachinesRecord:
    """The machines record of the test's home. Each `add` reads the file, puts in one
    machine and writes the whole file again, so records made apart share it."""

    @property
    def path(self) -> Path:
        from moxi import paths as core_paths

        return core_paths.Layout("machines").config_file()

    def tables(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        return tomllib.loads(self.path.read_text(encoding="utf-8")).get("machines", {})

    def add(self, name: str, **keys):
        """Record the machine `name` with `keys` (`os` is `linux` unless given), in place
        of one of that name; returns the record's `Machine`."""
        tables = self.tables()
        tables[name] = {"os": "linux", **keys}
        self.write(tables)
        return self.machine(name)

    def remove(self, name: str) -> None:
        tables = self.tables()
        tables.pop(name, None)
        self.write(tables)

    def write(self, tables: dict[str, dict]) -> None:
        lines = []
        for name, table in tables.items():
            lines.append(f"[machines.{name}]")
            lines += [f"{key} = {json.dumps(value)}" for key, value in table.items()]
        self.write_text("\n".join(lines) + "\n")

    def write_text(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")

    def machine(self, name: str):
        return machines_api().machine(name)


def machines_api():
    """machines' API at the interface rounds reads, loaded the way rounds loads it; a
    test fails here when machines can't be loaded."""
    from moxi import modules
    from moxi_rounds import settings

    found = modules.load(settings.MACHINES, interface=settings.MACHINES_INTERFACE)
    assert found.ok, found.reason
    return found.api


def lane_of(machine, shared_lock: str | None = None) -> dict:
    """The lane on `machine` as rounds' settings give it (`settings.lane`)."""
    return {"machine": machine, "host": machine.host, "moxi": machine.moxi,
            "connect_timeout_s": machine.connect_timeout_s, "shared_lock": shared_lock}

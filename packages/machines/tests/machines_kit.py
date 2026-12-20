"""What machines' tests share: the record written to the test's config root, and the
stand-in ssh (`fake_ssh.py`) that answers for made-up hosts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from moxi import config, paths

FAKE_SSH = Path(__file__).with_name("fake_ssh.py")


def config_file() -> Path:
    """machines' config file in this test's config root."""
    return paths.Layout("machines").config_file()


def write_record(text: str) -> Path:
    """Write `text` as machines' config file and return its path."""
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class FakeSsh:
    """The stand-in ssh: `hosts` maps a host to how it answers (see `fake_ssh.py`), and
    `words` is the `ssh` list a machine names to use it."""

    def __init__(self, tmp_path: Path, hosts: dict):
        self.setup = tmp_path / "fake-ssh.json"
        self.log = tmp_path / "fake-ssh.log"
        self.hosts = hosts
        self.save()

    def save(self) -> None:
        self.setup.write_text(json.dumps({"log": str(self.log), "hosts": self.hosts}),
                              encoding="utf-8")

    @property
    def words(self) -> list[str]:
        return [sys.executable, str(FAKE_SSH), str(self.setup)]

    def toml(self) -> str:
        """The `ssh = [...]` line that points a machine at the stand-in."""
        return f"ssh = {json.dumps(self.words)}\n"

    def calls(self) -> list[list[str]]:
        """The words of each session the stand-in was asked for, in order."""
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]


def linux(moxi: str | None = "0.1.12") -> dict:
    return {"shell": "posix", "system": "Linux", "moxi": moxi}


def macos(moxi: str | None = None) -> dict:
    return {"shell": "posix", "system": "Darwin", "moxi": moxi}


def powershell(moxi: str | None = None) -> dict:
    return {"shell": "powershell", "moxi": moxi}


def cmd(moxi: str | None = None) -> dict:
    return {"shell": "cmd", "moxi": moxi}


def history() -> list[dict]:
    """The config history's lines for machines' file."""
    return config.history("machines")


def short_lock_wait(monkeypatch) -> None:
    """Make a write wait a fifth of a second for the config file's lock."""
    monkeypatch.setattr(config, "LOCK_TIMEOUT", 0.2)

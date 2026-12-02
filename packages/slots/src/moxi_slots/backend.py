"""The private multiplexer backend protocol and backend selection.

Every slots operation that talks to the terminal multiplexer goes through `current()`,
which picks the platform's backend (`TmuxBackend` on Linux, WSL2 and macOS). Tests can
replace the active backend with `use()` to exercise the backend-neutral code against a
fake without touching a real multiplexer.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from moxi.doctor import Row

    from .answer import Frame
    from .model import Ended, Job, Listing, PaneUse, Placed
    from .registry import Registry
    from .support import Support


class PaneHandle(Protocol):
    """One run pane that `answer.drive` can read, key and watch."""

    number: int
    pane_id: str

    def read(self) -> Frame | None: ...

    def send(self, key: str) -> None: ...

    def ended(self, timeout_s: float) -> bool: ...

    def ansi(self) -> str: ...

    def now(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class Backend(Protocol):
    """The operations a slots multiplexer backend supplies."""

    name: str

    def supported(self) -> Support: ...

    def setup(self) -> int: ...

    def ping(self, timeout_s: float | None = None) -> int | None: ...

    def ensure(self, *, wait_s: float | None = None) -> int: ...

    def snapshot(self, reg: Registry, *, now: float | None = None) -> Listing: ...

    def create_slot(self, number: int, reg: Registry) -> None: ...

    def kill_slot(self, number: int, reg: Registry) -> None: ...

    def attach_argv(self, number: int, reg: Registry) -> list[str]: ...

    def attach_env(self, argv: list[str],
                   env: Mapping[str, str] | None = None) -> dict[str, str]: ...

    def quote_argv(self, argv: list[str]) -> str: ...

    def start_run(self, slot: int | str | None, argv: list[str], *,
                  env: dict[str, str], cwd: str, label: str, meta: dict | None,
                  hold: str | None, create: bool, status_trusted: bool) -> Placed: ...

    def respawn_run(self, slot: int | str, argv: list[str], *,
                    env: dict[str, str], cwd: str, label: str, meta: dict | None,
                    hold: str | None, status_trusted: bool) -> Placed: ...

    def move_home(self, number: int, reg: Registry) -> bool: ...

    def move_to_run(self, number: int, reg: Registry) -> bool: ...

    def wait_ended(self, number: int, *, pane_id: str, timeout_s: float) -> Ended: ...

    def list_jobs(self) -> list[Job]: ...

    def run_job(self, name: str, argv: list[str], *, env: dict[str, str],
                cwd: str) -> Job: ...

    def open_pane(self, number: int, pane_id: str) -> PaneHandle: ...

    def pane_use(self, number: int, pane_id: str) -> PaneUse: ...

    def health_row(self) -> Row: ...

    def doctor_rows(self) -> Iterator[Row]: ...

    def run_server(self, argv: list[str]) -> int: ...


_override: Backend | None = None
_tmux_instance: Backend | None = None
_wezterm_instance: Backend | None = None


@contextmanager
def use(fake: Backend) -> Iterator[Backend]:
    """Use `fake` as the active backend for the block."""
    global _override
    previous = _override
    _override = fake
    try:
        yield fake
    finally:
        _override = previous


def current() -> Backend:
    """The active backend for this system (or the test override from `use`)."""
    if _override is not None:
        return _override
    from . import support

    if support.system() == support.WINDOWS:
        global _wezterm_instance
        if _wezterm_instance is None:
            from .wezterm import WezTermBackend

            _wezterm_instance = WezTermBackend()
        return _wezterm_instance
    global _tmux_instance
    if _tmux_instance is None:
        from .tmux_backend import TmuxBackend

        _tmux_instance = TmuxBackend()
    return _tmux_instance


__all__ = ["PaneHandle", "Backend", "use", "current"]

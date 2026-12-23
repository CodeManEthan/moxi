"""One answer check for comms' connector tool tests."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from moxi_dev.testing import change_time_settings, move_wall_clock
from moxi_comms import connector
from moxi_comms.connector import tools as tools_mod

check_answer = pytest.importorskip("moxi_connector.testing").check_answer


def move_connector_clock(worker):
    """Move connector module clocks and the tool worker's construction-bound clock."""
    prefix = connector.__name__
    modules = tuple(module for name, module in sorted(sys.modules.items())
                    if module is not None and (name == prefix or name.startswith(prefix + ".")))
    return move_wall_clock(modules, instances=(worker,))


def check(worker, name, result) -> None:
    """Check one answer against comms' schema and declared render."""
    check_answer(result, output_schema=tools_mod.OUTPUTS[name],
                 render=connector.RENDERS.get(name), settings=change_time_settings,
                 clock=lambda: move_connector_clock(worker))


def interface_3(api):
    """The host's interface as a host older than interface 6 offers it: sections, the
    session hand-off and the note, no `check_identifier`, no reply line, and a
    `Provider` that takes no `on_identified_session`."""
    def provider(**kw):
        assert not {"on_identified_session", "reply_key", "reply_line"} & set(kw), kw
        return api.Provider(**kw)

    names = ("Ctx", "Gate", "NOTE_MAX_CHARS", "Reading", "Result", "Section", "StatusRow",
             "Tool")
    return SimpleNamespace(Provider=provider, **{n: getattr(api, n) for n in names})


def host_at(monkeypatch, top: int) -> None:
    """Make the installed host one that offers interfaces 1 to `top` only: comms' load of
    any later interface is refused, as `moxi.modules.load` refuses it."""
    real = connector.modules.load

    def load(name, interface=None, **kw):
        if name == connector.MODULE and interface is not None and interface > top:
            return SimpleNamespace(ok=False, api=None, state="broken",
                                   reason=f"offers interfaces 1 to {top}; the caller "
                                          f"speaks {interface}")
        return real(name, interface=interface, **kw)

    monkeypatch.setattr(connector.modules, "load", load)


__all__ = ["check", "host_at", "interface_3"]

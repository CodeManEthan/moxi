"""The module other code reaches comms by: `moxi.modules.load("comms").api`.

It is `moxi_comms.api`, loaded when a name first needs it. Every name is read from
`moxi_comms.api` at each use, so a name added or replaced there is seen here with nothing
to list. The names of `moxi_comms.session_names` come from that small module instead while
nothing has loaded `moxi_comms.api`, so asking for the calling session's own name doesn't
load the rest of comms.

Setting or deleting a name here does it on `moxi_comms.api`, so this module never holds a
copy that hides the one there. Its own dunder names (`__file__`, `__spec__`) stay its own,
all but `__all__`.
"""

import importlib as _importlib
import sys as _sys
import types as _types

from . import session_names as _session_names

_API = "moxi_comms.api"


def _is_own(name: str) -> bool:
    """Whether `name` is a dunder name this module answers for itself."""
    return name.startswith("__") and name.endswith("__") and name != "__all__"


def __getattr__(name: str):
    if _is_own(name):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if _API not in _sys.modules and name in _session_names.__all__:
        return getattr(_session_names, name)
    return getattr(_importlib.import_module(_API), name)


def __dir__() -> list[str]:
    return dir(_importlib.import_module(_API))


class _Public(_types.ModuleType):
    """This module's type, which sets and deletes names on `moxi_comms.api`."""

    def __setattr__(self, name: str, value) -> None:
        if _is_own(name):
            super().__setattr__(name, value)
        else:
            setattr(_importlib.import_module(_API), name, value)

    def __delattr__(self, name: str) -> None:
        if _is_own(name):
            super().__delattr__(name)
        else:
            delattr(_importlib.import_module(_API), name)


_sys.modules[__name__].__class__ = _Public

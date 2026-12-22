"""The names held for the connector: `[connector] identity` and `identities`
(`ConnectorConfig.names`), global names that only a binding of adapter kind `connector`
binds while the connector module is installed.

Small functions over what they are given, so a test can call them without a daemon. The
daemon reads the names at each bind (`Daemon._register`); `api.identity_state` reads them
at each question. Nothing is held without the connector module, and a question this
module can't answer holds nothing: the caller treats a failure here as no held names.
"""

from __future__ import annotations

from moxi import modules

from .scoping import GLOBAL, qualify

#: The module whose installation holds the connector's names.
CONNECTOR_MODULE = "connector"

#: The words of a refused bind, formatted with the qualified name.
HELD_BIND = ("{q} is held for the connector ([connector] in comms' config): only the "
             "connector binds it. Pick another name.")


def connector_installed() -> bool:
    """Whether the connector module is installed: `moxi.modules.announced` answers any
    state but absent, so an installed module that can't load counts. `announced` imports
    no API module and keeps its answer for the process's life."""
    return modules.announced(CONNECTOR_MODULE).state != modules.ABSENT


def held_names(settings, *, installed: bool) -> frozenset:
    """The qualified names held for the connector under comms' settings `settings` (a
    `config.CommsConfig`): its connector names, as global names, while `installed`; none
    otherwise."""
    if not installed:
        return frozenset()
    return frozenset(qualify(name, GLOBAL) for name in settings.connector.names)


def is_held(qualified: str, held: frozenset) -> bool:
    """Whether the qualified name `qualified` is one of `held`. A name in a scope other
    than the global one is another name, never held."""
    return qualified in held


def bind_refusal(qualified: str) -> str:
    """The one line a refused bind of the held name `qualified` says."""
    return HELD_BIND.format(q=qualified)

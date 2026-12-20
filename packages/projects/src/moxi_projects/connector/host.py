"""The host's provider interface, loaded once for projects' connector package: interface
5, `moxi.modules.load("connector", interface=5)`, whose `filekit` holds the path rules,
the safe read, the walk and the word search the file tools use. When that interface does
not load, importing this module raises `ImportError` with the reason, and so does
importing the provider."""

from __future__ import annotations

from moxi import modules

#: The host's module name, and the interface this provider is written against and
#: requires.
MODULE = "connector"
INTERFACE = 5


def interface():
    """The host's provider interface 5. A host that is missing, broken or too old raises
    `ImportError`."""
    found = modules.load(MODULE, interface=INTERFACE)
    if not found.ok or found.api is None:
        raise ImportError(f"projects' connector provider needs the connector module, "
                          f"interface {INTERFACE}: {found.reason or found.state}")
    return found.api


API = interface()
KIT = API.filekit

__all__ = ["API", "INTERFACE", "KIT", "MODULE", "interface"]

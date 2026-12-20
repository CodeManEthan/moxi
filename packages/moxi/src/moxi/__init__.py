"""Moxi's core.

Importing it notes whether this process started with the start mark, `MOXI_STARTED_BY`,
and sets the mark when it didn't, so every process a Moxi program starts carries it
(`moxi._mark`). It also takes `MOXI_CHECKOUT_STORE_UPGRADE` out of the environment and
keeps whether its value was `1`, so a command's answer cannot reach a child by accident.
"""

import os

#: Let loose code upgrade stores for this command. The value is consumed at the core's
#: first import; only the install setup child is given it again.
CHECKOUT_STORE_UPGRADE_ENV = "MOXI_CHECKOUT_STORE_UPGRADE"
_checkout_store_upgrade = os.environ.pop(CHECKOUT_STORE_UPGRADE_ENV, None) == "1"

from . import _mark

_mark.note()

from . import _guard  # noqa: E402 -- the start snapshot exists before the hook is armed

_guard.install()

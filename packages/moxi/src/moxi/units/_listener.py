"""Whether a socket the service manager passed (systemd, launchd) is listening.

macOS refuses `SO_ACCEPTCONN`, so there the answer is the TCP state in the first byte of
`TCP_CONNECTION_INFO`'s `struct tcp_connection_info`; elsewhere it is `SO_ACCEPTCONN`.
"""

from __future__ import annotations

import socket
import sys

# Not every Python names these two options; the values are the systems'.
_TCP_CONNECTION_INFO = getattr(socket, "TCP_CONNECTION_INFO", 0x106)
_SO_ACCEPTCONN = getattr(socket, "SO_ACCEPTCONN", 30 if sys.platform == "linux" else 2)
# `TCPS_LISTEN` in macOS' `netinet/tcp_fsm.h`.
_TCPS_LISTEN = 1
# Room for the whole `struct tcp_connection_info` (112 bytes); the system copies what it has.
_CONNECTION_INFO_BYTES = 128


def is_listener(sock: socket.socket) -> bool:
    """Whether `sock` is a listening socket, read from the system.

    On macOS by `getsockopt(IPPROTO_TCP, TCP_CONNECTION_INFO)`, whose first byte, the TCP
    state, is 1 for a listener; elsewhere by `getsockopt(SOL_SOCKET, SO_ACCEPTCONN)`. A
    read the system refuses, or an answer too short to hold the state, raises `OSError`:
    it never answers for a socket it could not read.
    """
    if sys.platform == "darwin":
        info = sock.getsockopt(socket.IPPROTO_TCP, _TCP_CONNECTION_INFO,
                               _CONNECTION_INFO_BYTES)
        if not info:
            raise OSError("the system's TCP_CONNECTION_INFO answer is too short to hold "
                          "the socket's state")
        return info[0] == _TCPS_LISTEN
    return bool(sock.getsockopt(socket.SOL_SOCKET, _SO_ACCEPTCONN))

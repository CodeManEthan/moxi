"""The person mark on one checked request to a loopback page server."""

from __future__ import annotations

import contextvars

#: The header the shell adds to a proxied request for a person-marked session.
PERSON_HEADER = "X-Moxi-Person"

#: Whether the request being dispatched carries exactly one true person header.
request_mark: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "moxi_ui_person_request", default=False)

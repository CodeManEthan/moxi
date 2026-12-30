"""Who an act is recorded as done by when nobody is named."""

from __future__ import annotations

import pytest
from moxi_rounds import actors
from moxi_rounds.errors import BadArgument


def test_the_os_users_name_is_the_default(monkeypatch):
    monkeypatch.setattr("getpass.getuser", lambda: "builder-1")

    assert actors.default() == "builder-1"


@pytest.mark.parametrize("exc", [
    KeyError("uid 4242"),
    OSError("no user"),
    ModuleNotFoundError("No module named 'pwd'", name="pwd"),
])
def test_a_user_with_no_name_is_refused_as_a_bad_argument(monkeypatch, exc):
    def nobody():
        raise exc

    monkeypatch.setattr("getpass.getuser", nobody)
    with pytest.raises(BadArgument, match="the user this runs as has no name"):
        actors.default()

"""`shut`: the two steps the verb and the page both take, writing nothing to stdout."""

from __future__ import annotations

import pytest
from uipage_kit import seed_grants

from moxi_connector import calllog, grants, settings, shut


@pytest.fixture
def applied(monkeypatch):
    import moxi.config

    got = []
    monkeypatch.setattr(moxi.config, "apply_units",
                        lambda module, key, **kw: got.append((module, key)) or [])
    return got


def test_revoke_every_grant_marks_each_by_its_caller_and_writes_one_row(config_file, capsys):
    config_file("")
    seed_grants()
    done = shut.revoke_every_grant(by="page")
    assert done == shut.Revoked(2)
    assert {g["revoked_by"] for g in grants.Store().view()["grants"].values()} == {"page"}
    rows = [r for r in calllog.read_rows() if r.get("kind") == "revoke"]
    assert [(r.get("all"), r.get("by"), r.get("count")) for r in rows] == [(True, "page", 2)]
    assert capsys.readouterr().out == ""


def test_revoke_every_grant_with_no_file_writes_none(config_file):
    config_file("")
    assert shut.revoke_every_grant(by="page") == shut.Revoked(0)
    assert not grants.grants_path().exists()
    assert list(calllog.read_rows()) == []


def test_revoke_every_grant_raises_on_a_file_that_doesnt_parse(config_file):
    config_file("")
    path = grants.grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json")
    with pytest.raises(ValueError):
        shut.revoke_every_grant(by="page")
    assert path.read_text() == "{not json"


def test_a_row_it_cant_write_is_returned_and_the_revoke_stands(config_file, monkeypatch):
    config_file("")
    seed_grants()
    failed = OSError("full")

    def event(*a, **kw):
        raise failed

    monkeypatch.setattr(calllog, "event", event)
    assert shut.revoke_every_grant(by="page") == shut.Revoked(2, failed)
    assert all(g["revoked"] for g in grants.Store().view()["grants"].values())


def test_switch_off_sets_the_switch_false_and_applies_its_units(config_file, applied, capsys):
    config_file("enabled = true\n")
    assert shut.switch_off(by="the connector's page") == []
    assert not settings.enabled() and applied == [("connector", "enabled")]
    assert capsys.readouterr().out == ""

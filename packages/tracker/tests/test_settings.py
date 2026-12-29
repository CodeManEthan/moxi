"""Tracker's schema and approval through the core config command."""

import json
from types import SimpleNamespace

import pytest

from moxi import cli, config, modules, terminal
from moxi_tracker import settings

# Each key, its shipped value and a different value to judge through the core.
KEYS = (
    ("accuracy_max_m", 200, 250),
    ("asleep_stale_after_s", 43200, 3600),
    ("door.enabled", False, True),
    ("door.port", 48763, 48764),
    ("driving_end_s", 180, 120),
    ("driving_speed_mps", 7.0, 8.5),
    ("driving_stale_after_s", 1800, 900),
    ("keep_days", 0, 5),
    ("lookup.daily_max", 500, 100),
    ("lookup.enabled", False, True),
    ("lookup.provider", "geoapify", "nominatim"),
    ("lookup.stop_s", 120, 60),
    ("lookup.url", "", "https://maps.example.com"),
    ("notify.enabled", False, True),
    ("place_stale_after_s", 1800, 900),
)


def test_every_setting_has_its_default():
    found = settings.current()
    assert dict(found.values) == {key: default for key, default, _ in KEYS}


@pytest.mark.parametrize(("key", "default", "changed"), KEYS)
def test_the_fence_covers_the_settings_reserved_for_the_person(key, default, changed):
    assert config.person_only("tracker", key, "set", default, text=False) is None
    why = config.person_only("tracker", key, "set", changed, text=False)
    if key == "door.port":
        assert why is None
    else:
        assert why and f"`{key}`" in why


def test_an_agent_asks_for_the_exact_change_before_writing(monkeypatch, capsys):
    command = ["config", "set", "tracker", "lookup.enabled", "true"]
    requests = []

    def ask_approval(module, words, digest, argv):
        requests.append((module, words, digest, argv))
        return SimpleNamespace(id="R1", outcome="asked", replies=True, lines=())

    def use_approval(module, request, digest):
        assert module == "moxi" and request == "R1"
        assert digest == requests[0][2]
        return SimpleNamespace(outcome="used")

    launcher = SimpleNamespace(
        state="present", reason=None,
        api=SimpleNamespace(ask_approval=ask_approval, use_approval=use_approval,
                            words_limit=lambda: 14000),
    )
    load = modules.load

    def with_launcher(name, **kwargs):
        return launcher if name == "launcher" else load(name, **kwargs)

    monkeypatch.setattr(modules, "load", with_launcher)
    monkeypatch.setattr(terminal, "person", lambda **kwargs: False)
    assert cli.main(command) == 75
    assert "Nothing has changed" in capsys.readouterr().err
    assert settings.current()["lookup.enabled"] is False
    (module, words, _, argv), = requests
    assert module == "moxi"
    assert "setting: tracker lookup.enabled" in words
    assert argv == ["moxi", *command]

    assert cli.main([*command, "--request", "R1"]) == 0
    assert settings.current()["lookup.enabled"] is True


def test_the_person_can_write_and_status_reads_the_switches(monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)
    assert cli.main(["config", "set", "tracker", "notify.enabled", "true"]) == 0
    assert settings.current()["notify.enabled"] is True
    capsys.readouterr()
    assert cli.main(["tracker", "status"]) == 0
    assert "notify.enabled: on" in capsys.readouterr().out
    assert cli.main(["tracker", "status", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["switches"] == {
        "door.enabled": False,
        "lookup.enabled": False,
        "notify.enabled": True,
    }

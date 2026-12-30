"""The door's two reaches, as tunnel reads them."""

import pytest

from moxi import modules
from moxi_tracker import settings
from moxi_tracker import tunnel as targets


def test_the_door_is_a_daemon_behind_its_switch():
    found = modules.load("tracker")
    assert found.ok
    assert found.daemons["door"]["command"] == "moxi-tracker-door"
    assert found.daemons["door"]["socket"] == {
        "addresses": ("127.0.0.1",), "setting": "door.port", "start": "login",
    }
    assert found.daemons["door"]["switch"] == "door.enabled"
    assert settings.current()["door.enabled"] is False


def test_both_targets_name_the_doors_one_port():
    assert targets.DOOR["reach"] == "own-devices"
    assert targets.DOOR_PUBLIC["reach"] == "public"
    assert targets.DOOR["port_setting"] == targets.DOOR_PUBLIC["port_setting"] == "door.port"
    declared = {ext.name: ext.load() for ext in modules.extensions("moxi.tunnel", module="tracker")}
    assert declared == {"tracker.door": targets.DOOR, "tracker.door-public": targets.DOOR_PUBLIC}


def test_tunnel_offers_both_reaches_and_one_at_a_time():
    declare = pytest.importorskip("moxi_tunnel.declare")
    found = declare.read()
    assert not [bad for bad in found.bad if bad.entry.startswith("tracker.")]
    private, public = found.targets["tracker/door"], found.targets["tracker/door-public"]
    assert (private.reach, public.reach) == ("own-devices", "public")
    port = settings.current()["door.port"]
    ports = {target.key: declare.loopback_port(target) for target in (private, public)}
    assert set(ports.values()) == {port}
    assert declare.same_port(port, {"tracker/door": port}, exclude="tracker/door-public") == [
        "tracker/door"]

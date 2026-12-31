"""The devices: what is listed, the real backends always named, and no real device in a
test."""

import sys

import pytest

from moxi_audio import api, devices
from moxi_audio.testing import fake_devices, null_backend


def test_devices_lists_the_outputs_then_the_inputs_without_a_monitor():
    with fake_devices():
        listed = api.devices()
    assert [(device.id, device.kind, device.is_default) for device in listed] == [
        ("fake-speakers", "output", True),
        ("fake-headphones", "output", False),
        ("fake-microphone", "input", True),
    ]
    assert not any(device.id.endswith(".monitor") for device in listed)


def test_a_monitor_is_no_output_to_open():
    with fake_devices(), pytest.raises(api.NoSuchDevice):
        api.open_output("fake-speakers.monitor", by="test")


def test_a_microphone_is_no_output_to_open():
    with fake_devices(), pytest.raises(api.NoSuchDevice):
        api.open_output("fake-microphone", by="test")


STAND_IN = devices.Found(id="auto_null", name="Sortie factice", kind="output", is_default=True)


def test_pulseaudios_stand_in_output_is_neither_listed_nor_the_default():
    from moxi_audio.testing import FAKE_DEVICES

    with fake_devices(listed=(STAND_IN, *FAKE_DEVICES)):
        listed = api.devices()
        with api.open_output(by="test") as stream:
            opened = stream.device.id
    assert "auto_null" not in [device.id for device in listed]
    assert [device.id for device in listed if device.kind == "output"] == [
        "fake-speakers", "fake-headphones"]
    assert opened == "fake-speakers"


def test_pulseaudios_stand_in_output_is_no_output_to_open():
    from moxi_audio.testing import FAKE_DEVICES

    with fake_devices(listed=(STAND_IN, *FAKE_DEVICES)) as kit, \
            pytest.raises(api.NoSuchDevice):
        api.open_output("auto_null", by="test")
    assert kit.speaker.opened == []


def test_with_no_sound_device_devices_raises_audio_unavailable():
    with fake_devices() as kit:
        kit.library.unavailable = True
        with pytest.raises(api.AudioUnavailable, match="No sound device on this computer."):
            api.devices()


def test_a_test_that_forgot_its_fake_never_reaches_the_library():
    with pytest.raises(RuntimeError, match="real sound library"):
        api.devices()
    with pytest.raises(RuntimeError, match="real sound library"):
        api.open_output(by="test")


@pytest.mark.parametrize(("platform", "names"), [
    ("win32", ("WASAPI",)),
    ("darwin", ("COREAUDIO",)),
    ("linux", ("PULSEAUDIO", "ALSA")),
    ("freebsd14", ("PULSEAUDIO", "ALSA")),
])
def test_audio_names_the_real_backends_and_never_the_null_one(platform, names):
    assert devices.real_backends(platform) == names
    assert "NULL" not in devices.real_backends(platform)


class _Refused(Exception):
    pass


class _Spy:
    """The parts of the library audio calls, each keeping the backends it was given and
    then failing as a computer with no backend does."""

    MiniaudioError = _Refused

    def __init__(self):
        import miniaudio

        self.Backend = miniaudio.Backend
        self.SampleFormat = miniaudio.SampleFormat
        self.calls = []
        spy = self

        class Devices:
            def __init__(self, backends=None):
                spy.calls.append(("Devices", backends))
                raise _Refused("cannot init context")

        class PlaybackDevice:
            def __init__(self, **kwargs):
                spy.calls.append(("PlaybackDevice", kwargs.get("backends")))
                raise _Refused("failed to init device")

        self.Devices = Devices
        self.PlaybackDevice = PlaybackDevice


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_no_call_to_the_library_leaves_the_backends_out(monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    spy = _Spy()
    library = devices.Miniaudio(module=spy)
    with pytest.raises(api.AudioUnavailable):
        library.found()
    found = devices.Found(id="x", name="x", kind="output", is_default=True)
    with pytest.raises(api.AudioUnavailable):
        library.open_playback(found, rate_hz=24000, pull=lambda frames: b"")
    expected = [spy.Backend[name] for name in devices.real_backends(platform)]
    assert spy.calls == [("Devices", expected), ("PlaybackDevice", expected)]
    assert all(spy.Backend.NULL not in backends for _, backends in spy.calls)


def test_device_ids_are_read_as_each_backend_spells_them():
    assert devices._id_text(b"alsa_output.pci.analog-stereo\0junk", "bytes") == \
        "alsa_output.pci.analog-stereo"
    assert devices._id_text("{0.0.0.00000000}.{abc}\0".encode("utf-16-le"), "wide") == \
        "{0.0.0.00000000}.{abc}"
    assert devices._id_text((3).to_bytes(4, "little") + b"\0" * 252, "number") == "3"


def test_the_null_backend_named_on_purpose_lists_and_plays_nowhere():
    with null_backend():
        listed = api.devices()
        assert listed and all(not device.id.endswith(".monitor") for device in listed)
        with api.open_output(by="test", rate_hz=8000) as stream:
            stream.write(b"\0\0" * 800)
            stream.finish()
            assert stream.played_ms() == 100


def test_importing_audio_loads_no_sound_library():
    import subprocess

    code = ("import sys, moxi_audio.api, moxi_audio.cli, moxi_audio.module; "
            "print('miniaudio' in sys.modules)")
    found = subprocess.run([sys.executable, "-P", "-c", code], capture_output=True,
                           text=True, check=True, timeout=60)
    assert found.stdout.strip() == "False"

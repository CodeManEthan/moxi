"""The speaker on the fake devices: it plays, one sound at a time, never while muted or in
quiet hours, and a device that is gone ends the stream."""

from datetime import datetime

import pytest

from moxi import times
from moxi_audio import api, state
from moxi_audio.testing import fake_devices

RATE_HZ = 8000


def tone(seconds: float) -> bytes:
    """A square wave of 16-bit mono samples, made here."""
    frames = int(seconds * RATE_HZ)
    return b"".join((8000 if (index // 20) % 2 else -8000).to_bytes(2, "little", signed=True)
                    for index in range(frames))


def local(hour: int, minute: int = 0) -> float:
    """A wall time at `hour:minute` today, in the zone Moxi shows times in."""
    zone = times.zone()
    today = datetime.now(zone)
    return today.replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()


def set_quiet(monkeypatch, text: str) -> None:
    monkeypatch.setattr(state, "quiet_between", lambda: text)


def test_a_sound_plays_whole_through_the_fake_speaker():
    sound = tone(1.0)
    with fake_devices() as kit, api.open_output(by="test", rate_hz=RATE_HZ) as stream:
        stream.write(sound)
        stream.finish()
        assert stream.played_ms() == 1000
        assert stream.device.id == "fake-speakers"
    assert bytes(kit.speaker.played) == sound
    assert set(kit.speaker.played_on) == {"fake-speakers"}


def test_the_named_output_is_the_one_that_plays():
    with fake_devices() as kit:
        with api.open_output("fake-headphones", by="test", rate_hz=RATE_HZ) as stream:
            stream.write(tone(0.1))
            stream.finish()
    assert set(kit.speaker.played_on) == {"fake-headphones"}


def test_one_sound_at_a_time_and_the_turn_passes_on_close():
    with fake_devices():
        first = api.open_output(by="agent-one", rate_hz=RATE_HZ, what="done.wav")
        with pytest.raises(api.Busy) as busy:
            api.open_output(by="agent-two", rate_hz=RATE_HZ)
        assert busy.value.by == "agent-one" and "done.wav" in str(busy.value)
        assert api.status().playing.by == "agent-one"
        first.close()
        assert api.status().playing is None
        api.open_output(by="agent-two", rate_hz=RATE_HZ).close()


def test_a_record_without_its_lock_is_no_sound(tmp_path):
    with fake_devices():
        state.state_dir().mkdir(parents=True, exist_ok=True)
        (state.state_dir() / state.PLAYING_FILE).write_text(
            '{"by": "gone", "what": "x", "pid": 1, "at": 1}', encoding="utf-8")
        assert api.status().playing is None
        api.open_output(by="test", rate_hz=RATE_HZ).close()


@pytest.mark.parametrize("by", ["person", "agent"])
def test_nothing_opens_while_muted(by):
    with fake_devices() as kit:
        state.mute(by=by)
        with pytest.raises(api.Muted) as muted:
            api.open_output(by="test", rate_hz=RATE_HZ)
        assert muted.value.marks == (by,)
        assert kit.speaker.opened == []


def test_nothing_opens_in_quiet_hours(monkeypatch):
    set_quiet(monkeypatch, "22:00-08:00")
    with fake_devices(start=local(23)) as kit:
        with pytest.raises(api.Muted, match="Quiet hours") as muted:
            api.open_output(by="test", rate_hz=RATE_HZ)
        assert muted.value.quiet and kit.speaker.opened == []
    with fake_devices(start=local(12)):
        api.open_output(by="test", rate_hz=RATE_HZ).close()


def test_a_mute_that_begins_midway_drops_the_rest_and_the_stream_plays_again_after():
    with fake_devices() as kit, api.open_output(by="test", rate_hz=RATE_HZ) as stream:
        stream.write(tone(2.0))
        kit.clock.move(0.5)
        state.mute(by="agent", for_minutes=1)
        with pytest.raises(api.Muted):
            stream.finish()
        assert not stream.waiting()
        played = len(kit.speaker.played)
        assert 0 < played < len(tone(2.0))
        with pytest.raises(api.Muted):
            stream.write(tone(0.1))
        kit.clock.move(61)
        stream.write(tone(0.1))
        stream.finish()
        assert len(kit.speaker.played) == played + len(tone(0.1))


def test_an_agents_short_mute_over_the_persons_open_one_is_still_silent_after_it():
    with fake_devices() as kit:
        state.mute(by="person")
        state.mute(by="agent", for_minutes=1)
        held = api.status()
        assert held.person_mute.until is None
        assert held.agent_mute.until == pytest.approx(kit.clock.time() + 60)
        kit.clock.move(61)
        held = api.status()
        assert held.agent_mute is None and held.person_mute is not None
        with pytest.raises(api.Muted) as muted:
            api.open_output(by="test", rate_hz=RATE_HZ)
        assert muted.value.marks == ("person",)


def test_an_agents_mute_never_shortens_one_that_holds():
    with fake_devices() as kit:
        state.mute(by="agent", for_minutes=30)
        kept = state.mute(by="agent", for_minutes=1)
        assert kept.until == pytest.approx(kit.clock.time() + 30 * 60)
        state.mute(by="agent")
        assert state.mute(by="agent", for_minutes=5).until is None


def test_unmute_clears_both_marks():
    with fake_devices():
        state.mute(by="person", for_minutes=10)
        state.mute(by="agent")
        assert [mark.by for mark in state.unmute()] == ["person", "agent"]
        assert api.status().mutes == ()


def test_a_device_that_takes_no_sound_for_two_seconds_is_lost():
    with fake_devices() as kit:
        stream = api.open_output(by="test", rate_hz=RATE_HZ)
        stream.write(tone(5.0))
        kit.clock.move(0.5)
        kit.speaker.lose()
        started = kit.clock.monotonic()
        with pytest.raises(api.DeviceLost):
            stream.finish()
        assert 2.0 <= kit.clock.monotonic() - started < 2.2
        assert len(kit.speaker.opened) == 1
        assert api.status().playing is None


def test_an_output_that_does_not_open_gives_the_turn_back():
    with fake_devices() as kit:
        kit.library.fail_open = api.AudioUnavailable()
        with pytest.raises(api.AudioUnavailable):
            api.open_output(by="test", rate_hz=RATE_HZ)
        assert api.status().playing is None
        api.open_output(by="test", rate_hz=RATE_HZ).close()


@pytest.mark.parametrize(("text", "span"), [
    ("", None),
    ("22:00-08:00", (22 * 60, 8 * 60)),
    ("13:30-14:00", (13 * 60 + 30, 14 * 60)),
])
def test_quiet_hours_read(text, span):
    assert state.quiet_span(text) == span


@pytest.mark.parametrize("text", ["22-08", "25:00-08:00", "10:00-10:00", "22:00 08:00"])
def test_quiet_hours_refused(text):
    with pytest.raises(ValueError):
        state.quiet_span(text)


@pytest.mark.parametrize(("hour", "quiet"), [(21, False), (22, True), (3, True), (8, False)])
def test_quiet_hours_run_past_midnight(hour, quiet):
    assert state.is_quiet("22:00-08:00", local(hour)) is quiet

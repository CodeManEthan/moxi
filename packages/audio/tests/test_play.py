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


def test_a_second_stream_of_the_same_program_is_busy_from_any_thread():
    import threading

    with fake_devices():
        first = api.open_output(by="agent-one", rate_hz=RATE_HZ, what="done.wav")
        with pytest.raises(api.Busy) as busy:
            api.open_output(by="agent-two", rate_hz=RATE_HZ)
        assert busy.value.by == "agent-one"
        seen = []

        def from_another_thread():
            try:
                api.open_output(by="agent-three", rate_hz=RATE_HZ).close()
            except api.Busy as exc:
                seen.append(exc.by)

        thread = threading.Thread(target=from_another_thread)
        thread.start()
        thread.join(5)
        assert seen == ["agent-one"]
        first.close()
        api.open_output(by="agent-two", rate_hz=RATE_HZ).close()


def test_a_refusal_of_the_write_guard_comes_through_as_itself(monkeypatch):
    from moxi import files, paths

    def refused(*args, **kwargs):
        raise paths.UnfencedTest("refused: a real place", call="lock")

    with fake_devices() as kit:
        monkeypatch.setattr(files, "lock", refused)
        with pytest.raises(paths.UnfencedTest):
            api.open_output(by="test", rate_hz=RATE_HZ)
        assert kit.speaker.opened == []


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


# -- the commands ---------------------------------------------------------------------

def wav(tmp_path, seconds: float, name: str = "done.wav") -> tuple:
    """A WAV file of `tone(seconds)` at the rate play plays at, made here."""
    import wave

    from moxi_audio import cli

    frames = int(seconds * cli.RATE_HZ)
    data = b"".join((6000 if (index // 30) % 2 else -6000).to_bytes(2, "little", signed=True)
                    for index in range(frames))
    path = tmp_path / name
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(cli.RATE_HZ)
        fh.writeframes(data)
    return path, data


def run(*argv):
    from moxi_audio import cli

    lines = []
    code = cli.main(list(argv), say=lines.append)
    return code, "\n".join(lines)


@pytest.fixture
def person(monkeypatch):
    from moxi_audio import cli

    monkeypatch.setattr(cli, "_is_person", lambda: True)


@pytest.fixture
def agent(monkeypatch):
    from moxi_audio import cli

    monkeypatch.setattr(cli, "_is_person", lambda: False)


def test_play_plays_the_file_through_the_fake_output(tmp_path, agent):
    path, data = wav(tmp_path, 1.0)
    with fake_devices() as kit:
        code, out = run("play", str(path))
    assert (code, out) == (0, "Played done.wav, 1.0 s, on Fake Speakers.")
    assert bytes(kit.speaker.played) == data


def test_play_waits_its_turn(tmp_path, agent):
    path, data = wav(tmp_path, 0.5)
    with fake_devices() as kit:
        first = api.open_output(by="another", rate_hz=RATE_HZ, what="alarm.wav")
        kit.clock.call_after(1.0, first.close)
        started = kit.clock.monotonic()
        code, out = run("play", str(path))
        assert kit.clock.monotonic() - started >= 1.0
    assert code == 0 and out.startswith("Played done.wav")
    assert bytes(kit.speaker.played) == data


def test_play_says_who_plays_when_the_wait_runs_out(tmp_path, agent):
    path, _ = wav(tmp_path, 0.5)
    with fake_devices() as kit:
        first = api.open_output(by="another", rate_hz=RATE_HZ, what="alarm.wav")
        code, out = run("play", str(path), "--wait-s", "1")
        first.close()
    assert code == 75
    assert out == "Not played: Another sound plays now, by another: alarm.wav. Waited 1 s."
    assert len(kit.speaker.opened) == 1


@pytest.mark.parametrize("by", ["person", "agent"])
def test_play_is_silent_while_muted(tmp_path, agent, by):
    path, _ = wav(tmp_path, 0.5)
    with fake_devices() as kit:
        state.mute(by=by)
        code, out = run("play", str(path))
    assert code == 75 and out.startswith("Not played: Audio is muted by")
    assert "Played" not in out and kit.speaker.opened == []


def test_play_is_silent_in_quiet_hours(tmp_path, agent, monkeypatch):
    path, _ = wav(tmp_path, 0.5)
    set_quiet(monkeypatch, "22:00-08:00")
    with fake_devices(start=local(2)) as kit:
        code, out = run("play", str(path))
    assert (code, out) == (75, "Not played: Quiet hours hold (22:00-08:00): nothing plays.")
    assert kit.speaker.opened == []


def test_a_mute_midway_stops_the_sound_and_says_so(tmp_path, agent):
    path, data = wav(tmp_path, 2.0)
    with fake_devices() as kit:
        kit.clock.call_after(0.5, lambda: state.mute(by="agent"))
        code, out = run("play", str(path))
    # The stream looks at the mutes every 0.1 s, so the sound stops within that.
    assert code == 75
    assert out.startswith(("Stopped after 0.5 s of 2.0 s: Audio is muted",
                           "Stopped after 0.6 s of 2.0 s: Audio is muted"))
    assert 0 < len(kit.speaker.played) < len(data)


def test_with_no_sound_device_play_exits_1_and_never_says_played(tmp_path, agent):
    path, _ = wav(tmp_path, 0.5)
    with fake_devices() as kit:
        kit.library.unavailable = True
        code, out = run("play", str(path))
    assert (code, out) == (1, "Not played: No sound device on this computer.")


def test_with_only_pulseaudios_stand_in_play_exits_1_and_never_says_played(tmp_path, agent):
    from moxi_audio import devices

    path, _ = wav(tmp_path, 0.5)
    no_card = (devices.Found(id="auto_null", name="Dummy Output", kind="output",
                             is_default=True),
               devices.Found(id="auto_null.monitor", name="Monitor of Dummy Output",
                             kind="input", is_default=True))
    with fake_devices(listed=no_card) as kit:
        code, out = run("play", str(path))
    assert (code, out) == (1, "Not played: No sound device on this computer.")
    assert kit.speaker.opened == []


def test_a_lost_device_ends_the_play_with_exit_1(tmp_path, agent):
    path, _ = wav(tmp_path, 3.0)
    with fake_devices() as kit:
        kit.clock.call_after(0.5, kit.speaker.lose)
        code, out = run("play", str(path))
    assert code == 1 and "Fake Speakers stopped playing" in out and "Played" not in out


def test_an_agents_sound_lasts_at_most_play_longest_s(tmp_path, monkeypatch):
    from moxi_audio import cli

    path, _ = wav(tmp_path, 2.0)
    monkeypatch.setattr(state, "quiet_between", lambda: "")
    monkeypatch.setattr("moxi_audio.settings.current", lambda: {
        "play.enabled": True, "play.longest_s": 1, "play.quiet_between": ""})
    with fake_devices() as kit:
        monkeypatch.setattr(cli, "_is_person", lambda: False)
        code, out = run("play", str(path))
        assert code == 1 and "an agent's sound lasts at most 1 s" in out
        assert kit.speaker.opened == []
        monkeypatch.setattr(cli, "_is_person", lambda: True)
        assert run("play", str(path))[0] == 0


def test_play_turned_off_plays_nothing(tmp_path, agent, monkeypatch):
    path, _ = wav(tmp_path, 0.5)
    monkeypatch.setattr("moxi_audio.settings.current", lambda: {
        "play.enabled": False, "play.longest_s": 60, "play.quiet_between": ""})
    with fake_devices() as kit:
        code, out = run("play", str(path))
    assert (code, out) == (1, "Not played: playing is turned off (play.enabled).")
    assert kit.speaker.opened == []


def test_play_refuses_a_missing_file_and_one_that_holds_no_sound(tmp_path, agent):
    junk = tmp_path / "notes.wav"
    junk.write_text("no sound here", encoding="utf-8")
    with fake_devices():
        assert run("play", str(tmp_path / "gone.wav"))[0] == 1
        code, out = run("play", str(junk))
    assert code == 1 and "no sound file this reads" in out


def test_devices_list_names_each_device_and_no_monitor(agent):
    with fake_devices():
        code, out = run("devices", "list")
    assert code == 0
    assert out.splitlines() == [
        "Outputs:",
        "  Fake Speakers (default)  [fake-speakers]",
        "  Fake Headphones  [fake-headphones]",
        "Microphones:",
        "  Fake Microphone (default)  [fake-microphone]",
    ]


def test_devices_list_with_no_sound_device(agent):
    with fake_devices() as kit:
        kit.library.unavailable = True
        assert run("devices", "list") == (0, "No sound device on this computer.")


def test_an_agents_mute_over_the_persons_keeps_play_silent_after_its_minute(
        tmp_path, monkeypatch):
    from moxi_audio import cli

    path, _ = wav(tmp_path, 0.5)
    with fake_devices() as kit:
        monkeypatch.setattr(cli, "_is_person", lambda: True)
        assert run("mute")[0] == 0
        monkeypatch.setattr(cli, "_is_person", lambda: False)
        code, out = run("mute", "--for-minutes", "1")
        assert code == 0 and out.startswith("Muted by an agent, until ")
        status = run("status")[1].splitlines()
        assert status[0] == "The person's mute: until unmuted"
        assert status[1].startswith("An agent's mute: until ")
        kit.clock.move(61)
        assert run("status")[1].splitlines()[:2] == [
            "The person's mute: until unmuted", "An agent's mute: none"]
        code, out = run("play", str(path))
    assert code == 75 and out == ("Not played: Audio is muted by the person until unmuted: "
                                  "nothing plays.")
    assert kit.speaker.opened == []


def test_only_the_person_unmutes(monkeypatch):
    from moxi_audio import cli

    with fake_devices():
        state.mute(by="person")
        state.mute(by="agent")
        monkeypatch.setattr(cli, "_is_person", lambda: False)
        code, out = run("unmute")
        assert code == 3
        assert out.endswith("moxi audio unmute") and "only the person" in out
        assert [mark.by for mark in api.status().mutes] == ["person", "agent"]
        monkeypatch.setattr(cli, "_is_person", lambda: True)
        assert run("unmute") == (0, "Unmuted.")
        assert api.status().mutes == ()
        assert run("unmute") == (0, "Nothing was muted.")


def test_status_says_what_plays_now(agent, monkeypatch):
    set_quiet(monkeypatch, "22:00-08:00")
    with fake_devices(start=local(12)):
        stream = api.open_output(by="an agent", rate_hz=RATE_HZ, what="done.wav")
        lines = run("status")[1].splitlines()
        stream.close()
        after = run("status")[1].splitlines()
    assert lines[:3] == ["The person's mute: none", "An agent's mute: none",
                         "Quiet hours: 22:00-08:00, don't hold now"]
    assert lines[3].startswith("Plays now: done.wav, by an agent, since ")
    assert after[3] == "Plays now: nothing"


@pytest.mark.parametrize("argv", [["mute", "--for-minutes", "0"], ["play", "x", "--wait-s", "-1"]])
def test_the_commands_refuse_numbers_out_of_range(argv):
    from moxi_audio import cli

    with pytest.raises(SystemExit) as stopped:
        cli.main(argv, say=lambda line: None)
    assert stopped.value.code == 2


# -- the settings ---------------------------------------------------------------------

@pytest.mark.parametrize(("key", "value", "asked"), [
    ("play.enabled", False, False),
    ("play.longest_s", 30, False),
    ("play.longest_s", 120, True),
    ("play.quiet_between", "22:00-08:00", True),
])
def test_an_agents_change_is_asked_where_it_lets_more_sound_through(key, value, asked):
    from moxi import config

    words = config.person_only("audio", key, "set", value, text=False)
    assert bool(words) is asked
    if asked:
        assert f"`{key}`" in words


def test_turning_play_back_on_is_asked():
    from moxi import config
    from moxi_audio import settings

    off = config.check_text("audio", settings.schema(), "[play]\nenabled = false\n")
    on = config.check_text("audio", settings.schema(), "")
    assert settings.person_only(off, on) == "Turning `play.enabled` on"
    assert settings.person_only(on, off) is None


@pytest.mark.parametrize("text", ['[play]\nquiet_between = "late"\n',
                                  '[play]\nquiet_between = "22:00-22:00"\n',
                                  "[play]\nlongest_s = 0\n"])
def test_the_check_refuses_settings_that_name_no_hours_or_no_length(text):
    from moxi import config
    from moxi_audio import settings

    with pytest.raises(config.ConfigError):
        settings.check_text(text)
    settings.check_text('[play]\nquiet_between = "22:00-08:00"\nlongest_s = 10\n')


def test_the_start_line_says_how_to_play():
    from moxi import modules

    assert modules.announced("audio").start_line == "Play a sound file: moxi audio play FILE."

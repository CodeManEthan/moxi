"""Speech to text of a sound file: reading WAV files, the question before the model's
download, the words printed, and `api.file_instructions`.

The everyday tests hear through a stand-in recognizer. The real model hears the recorded
sentence in one slow test, which downloads it from its publisher (`live`).

sentence.wav is one sentence said by eSpeak NG 1.51, a formant synthesizer, so no
person's voice is in it: 16-bit mono at 16 kHz, 3.5 s.
"""

import array
import subprocess
import sys
import wave
from pathlib import Path

import pytest

from moxi import terminal
from moxi_voice import api, cli, hear, models

SENTENCE = Path(__file__).with_name("sentence.wav")
#: The words spoken in sentence.wav.
SENTENCE_WORDS = "Please read the notes and tell me what changed today."


def write_wav(path, frames: bytes, *, channels=1, width=2, rate_hz=16000):
    with wave.open(str(path), "wb") as wav_fh:
        wav_fh.setnchannels(channels)
        wav_fh.setsampwidth(width)
        wav_fh.setframerate(rate_hz)
        wav_fh.writeframes(frames)
    return path


class StandInRecognizer:
    """Hears `words` in whatever it is given, and keeps what it was given."""

    def __init__(self, words):
        self.words = words
        self.heard = []

    def create_stream(self):
        recognizer = self

        class Stream:
            result = type("Result", (), {"text": f" {recognizer.words} "})()

            def accept_waveform(self, rate_hz, samples):
                recognizer.heard.append((rate_hz, len(samples)))

        return Stream()

    def decode_stream(self, stream):
        pass


@pytest.fixture
def recognizer(monkeypatch):
    stand_in = StandInRecognizer(SENTENCE_WORDS)
    made = []

    def load(model, model_dir):
        made.append(model_dir)
        return stand_in

    monkeypatch.setitem(hear._LOADERS, "parakeet", load)
    stand_in.made = made
    return stand_in


def test_the_recorded_sentence_reads_as_one_channel_at_16_khz():
    sound = hear.read_wav(SENTENCE)
    assert sound.rate_hz == 16000
    assert 2.5 < len(sound.samples) / sound.rate_hz < 5.0
    assert max(abs(value) for value in sound.samples) <= 1.0
    assert max(abs(value) for value in sound.samples) > 0.1


def test_two_channels_and_other_sample_widths_read_as_one(tmp_path):
    stereo = array.array("h", [16384, -16384, 8192, 8192])
    sound = hear.read_wav(write_wav(tmp_path / "stereo.wav", stereo.tobytes(), channels=2))
    assert list(sound.samples) == [0.0, 0.25]
    eight = hear.read_wav(write_wav(tmp_path / "eight.wav", bytes([128, 192, 0]), width=1))
    assert list(eight.samples) == [0.0, 0.5, -1.0]
    three = (1 << 22).to_bytes(3, "little", signed=True) + (-(1 << 23)).to_bytes(
        3, "little", signed=True)
    deep = hear.read_wav(write_wav(tmp_path / "deep.wav", three, width=3, rate_hz=48000))
    assert (deep.rate_hz, list(deep.samples)) == (48000, [0.5, -1.0])


def test_a_file_that_is_not_a_wav_is_refused_before_anything_is_asked(
        tmp_path, model, server, person, capsys):
    other = tmp_path / "speech.mp3"
    other.write_bytes(b"ID3" + bytes(64))
    assert cli.main(["hear", str(other)]) == 2
    assert "is not a WAV file voice can read" in capsys.readouterr().err
    assert cli.main(["hear", str(tmp_path / "missing.wav")]) == 2
    assert "there is no file" in capsys.readouterr().err
    assert person[0] == [] and server.requests == []


def test_hear_without_the_model_and_nobody_at_the_keyboard_refuses_and_sends_nothing(
        model, server, recognizer, monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda **kwargs: False)
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("asked nobody"))
    assert cli.main(["hear", str(SENTENCE)]) == 3
    captured = capsys.readouterr()
    assert "`moxi voice models install`" in captured.err and captured.out == ""
    assert server.requests == [] and recognizer.made == []


def test_hear_without_the_model_and_a_no_hears_nothing_and_sends_nothing(
        model, server, recognizer, person, capsys):
    person[1].append("n")
    assert cli.main(["hear", str(SENTENCE)]) == 1
    assert person[0] == [models.question(model) + " [y/N] "]
    assert capsys.readouterr().out == ""
    assert server.requests == [] and recognizer.made == []


def test_hear_asks_downloads_once_and_prints_the_words(
        model, server, recognizer, person, capsys):
    person[1].append("y")
    assert cli.main(["hear", str(SENTENCE)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == SENTENCE_WORDS
    assert person[0] == [models.question(model) + " [y/N] "]
    assert server.requests == ["/stand-in.tar.bz2"]
    assert recognizer.made == [models.installed(model)]
    rate_hz, count = recognizer.heard[0]
    assert rate_hz == 16000 and count == len(hear.read_wav(SENTENCE).samples)
    assert cli.main(["hear", str(SENTENCE)]) == 0
    assert capsys.readouterr().out == SENTENCE_WORDS + "\n"
    assert len(person[0]) == 1 and len(server.requests) == 1


def test_a_file_with_no_words_says_so(tmp_path, model, server, recognizer, person, capsys):
    person[1].append("y")
    recognizer.words = ""
    quiet = write_wav(tmp_path / "quiet.wav", bytes(3200))
    assert cli.main(["hear", str(quiet)]) == 1
    assert "no words were heard in" in capsys.readouterr().err


def test_hear_without_the_speech_library_names_the_reinstall_and_asks_nothing(
        model, server, person, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "sherpa_onnx", None)
    person[1].append("y")
    assert cli.main(["hear", str(SENTENCE)]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.strip().splitlines() == [
        "moxi voice: the speech library sherpa-onnx is missing from voice's environment, "
        "so nothing can be heard; reinstall voice to bring it back "
        "(install it: moxi install voice)"]
    assert person[0] == [] and server.requests == []
    assert models.installed(model) is None


def test_importing_the_package_and_looking_for_the_library_loads_no_sherpa_onnx():
    probe = ("import sys, moxi_voice, moxi_voice.api, moxi_voice.cli, moxi_voice.hear\n"
             "assert moxi_voice.hear.library_present() in (True, False)\n"
             "print('sherpa_onnx' in sys.modules)")
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True,
                          timeout=60)
    assert (done.returncode, done.stdout.strip()) == (0, "False"), done.stderr


def test_file_instructions_name_the_command_for_that_file(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    line = api.file_instructions("/home/you/recordings/a talk.wav")
    assert line == ("To turn it into text on this computer: "
                    "moxi voice hear '/home/you/recordings/a talk.wav'")
    assert "\n" not in api.file_instructions(Path("plain.wav"))


@pytest.mark.slow
@pytest.mark.live
def test_the_real_model_hears_the_recorded_sentence_on_the_processor(person, capsys):
    """Downloads the real model, about 488 MB, after a yes, and hears sentence.wav."""
    if not SENTENCE.is_file():
        pytest.skip("sentence.wav is missing")
    asked, answers = person
    answers.append("y")
    assert cli.main(["hear", str(SENTENCE)]) == 0
    assert asked == [models.question(models.MODELS["parakeet"]) + " [y/N] "]
    words = capsys.readouterr().out.splitlines()[-1]
    assert _plain(words) == _plain(SENTENCE_WORDS)


def _plain(text):
    return [word.strip(".,!?").lower() for word in text.split()]


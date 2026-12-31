"""Speech to text of a sound file, on this computer's processor.

`read_wav(path)` reads an uncompressed PCM WAV file of any rate, sample width and number
of channels as one channel of samples between -1 and 1. `text(model, model_dir, sound)`
turns them into words with the model's recognizer. The recognizer of each row of the
models table is one function in `_LOADERS`, keyed by the row's name. sherpa-onnx is
imported only when a recognizer is made; `library_present()` looks for it without
loading it.
"""

from __future__ import annotations

import array
import importlib.util
import os
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

from .models import Model

#: The most processor threads one recognizer takes.
THREADS_MAX = 4
#: The speech library the recognizers come from: its import name and its distribution.
LIBRARY = "sherpa_onnx"
LIBRARY_DISTRIBUTION = "sherpa-onnx"


class NotReadable(Exception):
    """The file is missing, or isn't a WAV file voice can read."""


@dataclass(frozen=True)
class Sound:
    """One channel of samples between -1 and 1, at `rate_hz`."""

    rate_hz: int
    samples: array.array


_TYPECODES = {2: "h", 4: "i"}


def read_wav(path: str | os.PathLike) -> Sound:
    """The file's sound as one channel. Raises `NotReadable`."""
    where = Path(path)
    if not where.is_file():
        raise NotReadable(f"there is no file {where}")
    try:
        with wave.open(str(where), "rb") as wav_fh:
            channels, width = wav_fh.getnchannels(), wav_fh.getsampwidth()
            rate_hz = wav_fh.getframerate()
            raw = wav_fh.readframes(wav_fh.getnframes())
    except (wave.Error, EOFError, OSError) as exc:
        raise NotReadable(f"{where} is not a WAV file voice can read ({exc}); it reads "
                          "uncompressed PCM WAV") from exc
    values = _integers(raw, width)
    scale = float(1 << (8 * width - 1))
    if channels == 1:
        samples = array.array("f", (value / scale for value in values))
    else:
        samples = array.array("f", (sum(values[i:i + channels]) / (channels * scale)
                                    for i in range(0, len(values), channels)))
    return Sound(rate_hz, samples)


def _integers(raw: bytes, width: int) -> array.array:
    if width == 1:
        return array.array("h", (byte - 128 for byte in raw))
    if width == 3:
        return array.array("i", (int.from_bytes(raw[i:i + 3], "little", signed=True)
                                 for i in range(0, len(raw) - 2, 3)))
    if width not in _TYPECODES:
        raise NotReadable(f"a WAV file of {width}-byte samples can't be read")
    values = array.array(_TYPECODES[width])
    values.frombytes(raw[:len(raw) - len(raw) % width])
    if sys.byteorder == "big":
        values.byteswap()
    return values


def library_present() -> bool:
    """True when the speech library can be imported. Loads nothing."""
    try:
        return importlib.util.find_spec(LIBRARY) is not None
    except (ImportError, ValueError):
        return False


def _threads() -> int:
    return max(1, min(THREADS_MAX, os.cpu_count() or 1))


def _transducer(model: Model, model_dir: Path):
    import sherpa_onnx

    encoder, decoder, joiner, tokens = (str(model_dir / name) for name in model.needs)
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=encoder, decoder=decoder, joiner=joiner, tokens=tokens,
        model_type="nemo_transducer", num_threads=_threads(), provider="cpu")


#: How each row of the models table makes its recognizer.
_LOADERS = {
    "parakeet": _transducer,
}


def text(model: Model, model_dir: Path, sound: Sound) -> str:
    """The words `model`, installed in `model_dir`, hears in `sound`."""
    recognizer = _LOADERS[model.name](model, model_dir)
    stream = recognizer.create_stream()
    stream.accept_waveform(sound.rate_hz, sound.samples.tolist())
    recognizer.decode_stream(stream)
    return stream.result.text.strip()

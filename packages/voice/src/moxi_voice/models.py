"""The speech models voice can use, and getting and removing them.

`MODELS` is the table: one row each, with what the model is for, its languages, its size,
its licence and maker, what it runs on, and the one file it comes in, pinned by address
and SHA-256. The `speech_model` setting names the row to use.

A model is downloaded only after a yes to `question(model)`, asked of a person at the
keyboard (`moxi.terminal.person`); with nobody there `ensure` refuses and names the
command. The download goes to a file of its own beside the models (`.<name>.download`),
is checked against the pinned size and SHA-256 as it arrives, and is unpacked into a
second folder of its own (`.<name>.unpack`). Only a whole, checked and unpacked model is
moved to its own name, in one step, so a download that breaks off or whose SHA-256 is
wrong leaves nothing a later run takes for a model, and the next install clears what
such a run left.

The models live in voice's data folder, under `models/`, the store `models` the module
declares: `moxi voice models remove` or `moxi uninstall voice --purge` takes them away.
"""

from __future__ import annotations

import hashlib
import http.client
import os
import shutil
import tarfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from moxi import files, paths, terminal

MODULE = "voice"
#: The store the models live in, under voice's data folder.
STORE_DIR = "models"
#: How much of a download is read and checked at a time.
CHUNK_BYTES = 1 << 20
#: How long a download may wait for the next bytes before it counts as broken off.
READ_TIMEOUT_S = 60.0
#: The command a refusal names, for the person to type at their own terminal.
INSTALL_COMMAND = "moxi voice models install"

_EUROPEAN = ("Bulgarian", "Croatian", "Czech", "Danish", "Dutch", "English", "Estonian",
             "Finnish", "French", "German", "Greek", "Hungarian", "Italian", "Latvian",
             "Lithuanian", "Maltese", "Polish", "Portuguese", "Romanian", "Russian",
             "Slovak", "Slovenian", "Spanish", "Swedish", "Ukrainian")


@dataclass(frozen=True)
class Model:
    """One row of the models table."""

    name: str
    title: str
    purpose: str
    languages: tuple[str, ...]
    #: The download's size, as the publisher's release gives it.
    size_bytes: int
    licence: str
    licence_url: str
    maker: str
    maker_url: str
    runs_on: str
    #: Where the download comes from, in the question's words.
    source: str
    url: str
    sha256: str
    #: The folder the archive unpacks to, and the files in it the model needs.
    top_dir: str
    needs: tuple[str, ...]


MODELS: dict[str, Model] = {
    "parakeet": Model(
        name="parakeet",
        title="NVIDIA Parakeet TDT 0.6B v3, 8-bit",
        purpose="speech to text, with punctuation",
        languages=_EUROPEAN,
        size_bytes=488_140_948,
        licence="CC-BY-4.0",
        licence_url="https://creativecommons.org/licenses/by/4.0/",
        maker="NVIDIA",
        maker_url="https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3",
        runs_on="the processor of any computer",
        source="GitHub",
        url="https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
            "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2",
        sha256="45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d",
        top_dir="sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
        needs=("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"),
    ),
}


class Refused(Exception):
    """Nobody at the keyboard could answer the question before a download."""


class Declined(Exception):
    """The person answered no, or gave no answer, to the question before a download."""


class DownloadFailed(Exception):
    """A download that broke off, or whose file is not the pinned one; nothing was kept."""


def row(name: str) -> Model:
    """The table's row `name`. Raises `KeyError` naming the rows there are."""
    try:
        return MODELS[name]
    except KeyError:
        raise KeyError(f"no speech model {name!r}; the models are "
                       f"{', '.join(sorted(MODELS))}") from None


def megabytes(size_bytes: int) -> str:
    """A size in whole megabytes, as the question and the table show it: `488`, `1,618`."""
    return f"{round(size_bytes / 1_000_000):,}"


def question(model: Model) -> str:
    """The question asked before `model` is downloaded, its size and source from its row."""
    return (f"Download the speech model? {megabytes(model.size_bytes)} MB, once, from "
            f"{model.source}. Your voice is turned into text on this computer. The words "
            "then go to your agent, as if you had typed them.")


def models_dir(env=None) -> Path:
    """The folder the models are unpacked in: `models/` in voice's data folder."""
    return paths.Layout(MODULE).data_dir(env) / STORE_DIR


def model_dir(model: Model, env=None) -> Path:
    """Where `model` stands once installed, whether it is there or not."""
    return models_dir(env) / model.name


def installed(model: Model, env=None) -> Path | None:
    """The folder of `model`'s files when every file it needs is there, else None."""
    where = model_dir(model, env) / model.top_dir
    if all((where / name).is_file() for name in model.needs):
        return where
    return None


def _partials(model: Model, env=None) -> tuple[Path, Path]:
    base = models_dir(env)
    return base / f".{model.name}.download", base / f".{model.name}.unpack"


def _clear(*left: Path) -> None:
    for path in left:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.lexists(path):
            path.unlink(missing_ok=True)


def _ask_yes(text: str) -> bool:
    """Ask `text` at the terminal; only y or yes is a yes, and no answer is a no."""
    try:
        answer = input(f"{text} [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def ensure(model: Model, *, say: Callable[[str], None] = print,
           ask: Callable[[str], bool] = _ask_yes,
           opener: Callable[..., object] | None = None, env=None) -> Path:
    """`model`'s folder, downloading it first after a yes when it isn't installed.

    Raises `Refused` when nobody at the keyboard can answer, `Declined` on a no, and
    `DownloadFailed` when the download breaks off or isn't the pinned file. Nothing is
    downloaded or sent before the yes."""
    found = installed(model, env)
    if found is not None:
        return found
    if not terminal.person():
        raise Refused(f"the speech model {model.name} isn't installed, and nobody at the "
                      f"keyboard can answer before its download; run "
                      f"`{INSTALL_COMMAND}` in your own terminal")
    if not ask(question(model)):
        raise Declined(f"nothing was downloaded; `{INSTALL_COMMAND}` asks again")
    return download(model, say=say, opener=opener, env=env)


def download(model: Model, *, say: Callable[[str], None] = print,
             opener: Callable[..., object] | None = None, env=None) -> Path:
    """Download, check and unpack `model`, and put it in its place in one step.

    `opener` opens the address (`urllib.request.urlopen` by default). Call it only after
    the person's yes (`ensure`). A model another run installed by the time the lock is
    held is returned as it is: nothing is fetched and its folder isn't touched."""
    base = models_dir(env)
    files.private_dir(base)
    with files.lock(base / f".{model.name}.lock", timeout_s=0):
        # Another run may have put the model in place while this one asked its question.
        found = installed(model, env)
        if found is not None:
            say(f"The speech model {model.name} is already installed in "
                f"{model_dir(model, env)}.")
            return found
        part, unpack = _partials(model, env)
        _clear(part, unpack)
        try:
            say(f"Downloading {model.title}, {megabytes(model.size_bytes)} MB, from "
                f"{model.url}")
            _fetch(model, part, opener or urllib.request.urlopen)
            say("Unpacking it.")
            _unpack(model, part, unpack)
            target = model_dir(model, env)
            _clear(target)
            files.replace(unpack, target)
        finally:
            _clear(part, unpack)
    found = installed(model, env)
    if found is None:
        raise DownloadFailed(f"{model.name} was unpacked, but its files are not all there")
    say(f"The speech model {model.name} is installed in {model_dir(model, env)}.")
    return found


def _fetch(model: Model, part: Path, opener: Callable[..., object]) -> None:
    digest = hashlib.sha256()
    got = 0
    broke = (f"The download from {model.url} broke off after {{got:,}} of "
             f"{model.size_bytes:,} bytes. Nothing was kept; `{INSTALL_COMMAND}` "
             "tries again.")
    try:
        with opener(model.url, timeout=READ_TIMEOUT_S) as answer, open(part, "wb") as fh:
            while got <= model.size_bytes:
                chunk = answer.read(CHUNK_BYTES)
                if not chunk:
                    break
                digest.update(chunk)
                fh.write(chunk)
                got += len(chunk)
    except (OSError, http.client.HTTPException) as exc:
        raise DownloadFailed(broke.format(got=got) + f" ({exc})") from exc
    if got < model.size_bytes:
        raise DownloadFailed(broke.format(got=got))
    if got != model.size_bytes or digest.hexdigest() != model.sha256:
        raise DownloadFailed(
            f"The publisher's file at {model.url} has changed: it is not the file this "
            f"version of voice pins (SHA-256 {model.sha256}, {model.size_bytes:,} bytes). "
            "Nothing was kept. A version of voice that pins the new file is needed.")


def _unpack(model: Model, part: Path, unpack: Path) -> None:
    unpack.mkdir()
    try:
        with tarfile.open(part, "r:*") as archive_fh:
            archive_fh.extractall(unpack, filter="data")
    except (OSError, tarfile.TarError) as exc:
        raise DownloadFailed(f"{model.name}'s download could not be unpacked ({exc}). "
                             "Nothing was kept.") from exc
    missing = [name for name in model.needs if not (unpack / model.top_dir / name).is_file()]
    if missing:
        raise DownloadFailed(f"{model.name}'s download holds no {', '.join(missing)}. "
                             "Nothing was kept.")


def remove(model: Model, env=None) -> bool:
    """Take `model` away, with anything a broken download left; True when it was there."""
    target = model_dir(model, env)
    was_there = os.path.lexists(target)
    _clear(target, *_partials(model, env))
    return was_there

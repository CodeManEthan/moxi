"""The moxi voice command.

    moxi voice hear FILE                print the words spoken in a WAV file
    moxi voice models list              the models table, its makers and licences
    moxi voice models install [NAME]    download a model, after asking
    moxi voice models remove [NAME]     take a downloaded model away

NAME is a row of the models table; without it, the one the `speech_model` setting names.
`hear` uses the model that setting names, and asks to download it first when it isn't
installed.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from moxi import exit as codes
from moxi import files

from . import hear, models, settings
from .module import SUMMARY


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi voice") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=SUMMARY)
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    hear_parser = verbs.add_parser("hear", help="print the words spoken in a WAV file, "
                                                 "turned into text on this computer")
    hear_parser.add_argument("file", help="an uncompressed PCM WAV file")
    models_parser = verbs.add_parser("models", help="list, install or remove the models")
    acts = models_parser.add_subparsers(dest="act", metavar="ACT", required=True)
    acts.add_parser("list", help="the models table, with each model's maker and licence")
    for act, words in (("install", "download a model, after asking"),
                       ("remove", "take a downloaded model away")):
        acts.add_parser(act, help=words).add_argument(
            "name", nargs="?", choices=sorted(models.MODELS),
            help="the model; by default the one the speech_model setting names")
    args = parser.parse_args(argv)
    if args.verb == "hear":
        return _hear(args.file)
    if args.verb == "models":
        return _models(args)
    parser.print_help()
    return codes.OK


def _err(text: str) -> None:
    print(f"moxi voice: {text}", file=sys.stderr)


def chosen(name: str | None) -> models.Model:
    """The row `name` names, or the one the `speech_model` setting names."""
    return models.row(name or settings.current()["speech_model"])


def _models(args) -> int:
    if args.act == "list":
        print(table())
        return codes.OK
    model = chosen(args.name)
    if args.act == "remove":
        if models.remove(model):
            print(f"Removed the speech model {model.name}.")
        else:
            print(f"The speech model {model.name} is not installed.")
        return codes.OK
    if models.installed(model) is not None:
        print(f"The speech model {model.name} is already installed in "
              f"{models.model_dir(model)}.")
        return codes.OK
    return fetch(model)


def _hear(path: str) -> int:
    try:
        sound = hear.read_wav(path)
    except hear.NotReadable as exc:
        _err(str(exc))
        return codes.USAGE
    if not hear.library_present():
        from moxi.cli import install_hint

        _err(f"the speech library {hear.LIBRARY_DISTRIBUTION} is missing from voice's "
             f"environment, so nothing can be heard; reinstall voice to bring it back "
             f"({install_hint(models.MODULE)})")
        return codes.REFUSED
    model = chosen(None)
    code = fetch(model)
    if code != codes.OK:
        return code
    words = hear.text(model, models.installed(model), sound)
    if not words:
        _err(f"no words were heard in {path}")
        return codes.ERROR
    print(words)
    return codes.OK


def fetch(model: models.Model) -> int:
    """`models.ensure` for a command: its refusals and failures as a line and a code."""
    try:
        models.ensure(model)
    except models.Refused as exc:
        _err(str(exc))
        return codes.REFUSED
    except models.Declined as exc:
        _err(str(exc))
        return codes.ERROR
    except models.DownloadFailed as exc:
        _err(str(exc))
        return codes.ERROR
    except files.LockTimeout:
        _err(f"another download of {model.name} runs now; wait for it to end")
        return codes.TEMPFAIL
    return codes.OK


def table() -> str:
    """The models table as `moxi voice models list` prints it."""
    default = settings.current()["speech_model"]
    lines = []
    for model in models.MODELS.values():
        marks = ["the default" if model.name == default else "",
                 "installed" if models.installed(model) is not None else "not installed"]
        lines += [
            f"{model.name} ({', '.join(mark for mark in marks if mark)})",
            f"  {model.title}: {model.purpose}, on {model.runs_on}",
            f"  {len(model.languages)} languages: {', '.join(model.languages)}",
            f"  {models.megabytes(model.size_bytes)} MB to download, once, from "
            f"{model.source}",
            f"  made by {model.maker}, {model.maker_url}",
            f"  licence {model.licence}, {model.licence_url}",
        ]
    lines.append("Speech in another language has no model here.")
    return "\n".join(lines)

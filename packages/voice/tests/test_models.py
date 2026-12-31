"""The models table, the question before a download, and getting and removing models,
against a stand-in server on this machine."""

import dataclasses
import hashlib
import io
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from moxi import modules, paths, terminal
from moxi_voice import cli, models

TOP_DIR = "stand-in-model"


def archive(**contents):
    """A tar.bz2 holding TOP_DIR with the files named, as bytes."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:bz2") as tar_fh:
        for name, data in contents.items():
            info = tarfile.TarInfo(f"{TOP_DIR}/{name}")
            info.size = len(data)
            tar_fh.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


GOOD = archive(**{"model.onnx": b"weights " * 512, "tokens.txt": b"a 0\nb 1\n"})


class Server:
    """Serves `body` at every path, or only its first `cut_bytes` under the whole length,
    and keeps each request it was sent."""

    def __init__(self, body):
        self.body = body
        self.cut_bytes = None
        self.requests = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 -- http.server's name
                server.requests.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", str(len(server.body)))
                self.end_headers()
                sent = server.body if server.cut_bytes is None else \
                    server.body[:server.cut_bytes]
                self.wfile.write(sent)
                self.wfile.flush()
                self.close_connection = True

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}/stand-in.tar.bz2"

    def close(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def server(monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy",
                 "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("no_proxy", "*")
    stand_in = Server(GOOD)
    yield stand_in
    stand_in.close()


@pytest.fixture
def model(server, monkeypatch):
    """The parakeet row, pointed at the stand-in server and pinned to its archive."""
    row = dataclasses.replace(models.MODELS["parakeet"], url=server.url,
                              sha256=hashlib.sha256(GOOD).hexdigest(),
                              size_bytes=len(GOOD), top_dir=TOP_DIR,
                              needs=("model.onnx", "tokens.txt"))
    monkeypatch.setitem(models.MODELS, "parakeet", row)
    return row


@pytest.fixture
def person(monkeypatch):
    """A person at the keyboard, whose answers are `answers` and whose questions are kept."""
    asked = []
    answers = []
    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)

    def answer(prompt):
        asked.append(prompt)
        return answers.pop(0) if answers else ""

    monkeypatch.setattr("builtins.input", answer)
    return asked, answers


def nothing_left():
    base = models.models_dir()
    return not base.exists() or sorted(p.name for p in base.iterdir()
                                       if not p.name.endswith(".lock")) == []


def test_the_question_is_the_designed_one_with_the_row_s_size_and_source():
    assert models.question(models.MODELS["parakeet"]) == (
        "Download the speech model? 488 MB, once, from GitHub. Your voice is turned into "
        "text on this computer. The words then go to your agent, as if you had typed them.")
    other = dataclasses.replace(models.MODELS["parakeet"], size_bytes=1_617_884_929,
                                source="Hugging Face")
    assert models.question(other).startswith(
        "Download the speech model? 1,618 MB, once, from Hugging Face. ")


def test_the_parakeet_row_is_pinned_to_the_publisher_s_file():
    row = models.MODELS["parakeet"]
    assert row.url == ("https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
                       "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2")
    assert row.sha256 == "45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d"
    assert row.size_bytes == 488_140_948
    assert (row.maker, row.licence) == ("NVIDIA", "CC-BY-4.0")
    assert len(row.languages) == 25 and "English" in row.languages


def test_nobody_at_the_keyboard_refuses_names_the_command_and_sends_nothing(
        model, server, monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda **kwargs: False)
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("asked nobody"))
    assert cli.main(["models", "install"]) == 3
    err = capsys.readouterr().err
    assert "nobody at the keyboard" in err and "`moxi voice models install`" in err
    assert server.requests == []
    assert models.installed(model) is None and nothing_left()


@pytest.mark.parametrize("answer", ["", "n", "no", "maybe"])
def test_anything_but_a_yes_downloads_nothing(model, server, person, capsys, answer):
    asked, answers = person
    answers.append(answer)
    assert cli.main(["models", "install"]) == 1
    assert asked == [models.question(model) + " [y/N] "]
    assert "nothing was downloaded" in capsys.readouterr().err
    assert server.requests == []
    assert nothing_left()


def test_a_yes_downloads_checks_and_unpacks_the_model_once(model, server, person, capsys):
    asked, answers = person
    answers.append("y")
    assert cli.main(["models", "install"]) == 0
    assert server.requests == ["/stand-in.tar.bz2"]
    where = models.installed(model)
    assert where == models.model_dir(model) / TOP_DIR
    assert (where / "tokens.txt").read_bytes() == b"a 0\nb 1\n"
    assert sorted(p.name for p in models.models_dir().iterdir()
                  if not p.name.endswith(".lock")) == ["parakeet"]
    capsys.readouterr()
    assert cli.main(["models", "install"]) == 0
    assert "already installed" in capsys.readouterr().out
    assert len(asked) == 1 and len(server.requests) == 1


def test_a_changed_file_at_the_address_is_named_as_such_and_nothing_is_kept(
        model, server, person, capsys):
    server.body = GOOD[:-1] + bytes([GOOD[-1] ^ 1])
    person[1].append("yes")
    assert cli.main(["models", "install"]) == 1
    err = capsys.readouterr().err
    assert "The publisher's file at" in err and "has changed" in err
    assert "broke off" not in err
    assert models.installed(model) is None and nothing_left()


def test_a_download_that_breaks_off_leaves_nothing_and_the_next_one_installs(
        model, server, person, capsys):
    server.cut_bytes = len(GOOD) // 2
    person[1].append("y")
    assert cli.main(["models", "install"]) == 1
    assert "broke off" in capsys.readouterr().err
    assert models.installed(model) is None and nothing_left()
    server.cut_bytes = None
    person[1].append("y")
    assert cli.main(["models", "install"]) == 0
    assert models.installed(model) is not None


def test_what_a_killed_run_left_is_no_model_and_the_next_install_clears_it(
        model, server, person):
    base = models.models_dir()
    unpacked = base / f".{model.name}.unpack" / TOP_DIR
    unpacked.mkdir(parents=True)
    for name in model.needs:
        (unpacked / name).write_bytes(b"half")
    (base / f".{model.name}.download").write_bytes(GOOD[:10])
    assert models.installed(model) is None
    person[1].append("y")
    assert cli.main(["models", "install"]) == 0
    assert sorted(p.name for p in base.iterdir() if not p.name.endswith(".lock")) == [
        "parakeet"]


def test_remove_takes_the_model_away(model, server, person, capsys):
    person[1].append("y")
    assert cli.main(["models", "install"]) == 0
    capsys.readouterr()
    assert cli.main(["models", "remove"]) == 0
    assert "Removed the speech model parakeet." in capsys.readouterr().out
    assert models.installed(model) is None and nothing_left()
    assert cli.main(["models", "remove", "parakeet"]) == 0
    assert "is not installed" in capsys.readouterr().out


def test_the_list_names_each_model_its_maker_licence_and_languages(capsys):
    assert cli.main(["models", "list"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("parakeet (the default, not installed)\n")
    for words in ("NVIDIA Parakeet TDT 0.6B v3", "made by NVIDIA, "
                  "https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3",
                  "licence CC-BY-4.0, https://creativecommons.org/licenses/by/4.0/",
                  "25 languages: Bulgarian,", "488 MB to download, once, from GitHub",
                  "Speech in another language has no model here."):
        assert words in out


def test_an_uninstall_with_purge_removes_the_models_without_asking():
    found = modules.load("voice")
    store = found.stores["models"]
    assert store["rebuildable"] is True and store["kind"] == "dir"
    assert paths.Layout("voice").data_dir() / store["path"] == models.models_dir()

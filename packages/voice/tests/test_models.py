"""The models table, the question before a download, and getting and removing models,
against a stand-in server on this machine."""

import dataclasses
import hashlib
import io
import subprocess
import sys
import tarfile
import textwrap
import urllib.request

import pytest

from moxi import files, modules, paths, terminal
from moxi_voice import cli, models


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
    assert where == models.model_dir(model) / model.top_dir
    assert (where / "tokens.txt").read_bytes() == b"a 0\nb 1\n"
    assert sorted(p.name for p in models.models_dir().iterdir()
                  if not p.name.endswith(".lock")) == ["parakeet"]
    capsys.readouterr()
    assert cli.main(["models", "install"]) == 0
    assert "already installed" in capsys.readouterr().out
    assert len(asked) == 1 and len(server.requests) == 1


def test_a_changed_file_at_the_address_is_named_as_such_and_nothing_is_kept(
        model, server, person, capsys):
    good = server.body
    server.body = good[:-1] + bytes([good[-1] ^ 1])
    person[1].append("yes")
    assert cli.main(["models", "install"]) == 1
    err = capsys.readouterr().err
    assert "The publisher's file at" in err and "has changed" in err
    assert "broke off" not in err
    assert models.installed(model) is None and nothing_left()


def test_a_download_that_breaks_off_leaves_nothing_and_the_next_one_installs(
        model, server, person, capsys):
    server.cut_bytes = len(server.body) // 2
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
    unpacked = base / f".{model.name}.unpack" / model.top_dir
    unpacked.mkdir(parents=True)
    for name in model.needs:
        (unpacked / name).write_bytes(b"half")
    (base / f".{model.name}.download").write_bytes(server.body[:10])
    assert models.installed(model) is None
    person[1].append("y")
    assert cli.main(["models", "install"]) == 0
    assert sorted(p.name for p in base.iterdir() if not p.name.endswith(".lock")) == [
        "parakeet"]


def tree(root_dir):
    """Each file under `root_dir`, with its bytes and its time of change."""
    return sorted((str(path.relative_to(root_dir)), path.read_bytes(), path.stat().st_mtime_ns)
                  for path in root_dir.rglob("*") if path.is_file())


def test_a_model_another_run_installed_while_this_one_asked_is_kept_as_it_is(
        model, server, monkeypatch):
    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)
    where = models.model_dir(model) / model.top_dir
    opened = []
    before = []

    def the_other_run_finishes_while_the_person_answers(text):
        where.mkdir(parents=True)
        for name in model.needs:
            (where / name).write_bytes(b"the other run's " + name.encode())
        before.extend(tree(models.model_dir(model)))
        return True

    def opener(*args, **kwargs):
        opened.append(args)
        return urllib.request.urlopen(*args, **kwargs)

    assert models.installed(model) is None
    found = models.ensure(model, ask=the_other_run_finishes_while_the_person_answers,
                          opener=opener, say=lambda line: None)
    assert found == where
    assert opened == [] and server.requests == []
    assert tree(models.model_dir(model)) == before


#: Holds the lock file it is given until its standard input closes, on any system.
HOLDER = textwrap.dedent("""
    import sys
    from moxi import files
    with files.lock(sys.argv[1]):
        print("held", flush=True)
        sys.stdin.read()
""")


def test_a_second_download_while_one_runs_is_refused_and_sends_nothing(
        model, server, person, capsys):
    base = models.models_dir()
    files.private_dir(base)
    holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(base / ".parakeet.lock")],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        with pytest.raises(files.LockTimeout):
            models.download(model, say=lambda line: None)
        person[1].append("y")
        assert cli.main(["models", "install"]) == 75
        assert "another download of parakeet runs now" in capsys.readouterr().err
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)
    assert server.requests == []
    assert models.installed(model) is None and nothing_left()


def test_an_archive_with_a_path_out_of_the_unpack_dir_is_refused_and_nothing_is_kept(
        model, server, person, monkeypatch, capsys):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:bz2") as tar_fh:
        for name, data in ((f"{model.top_dir}/model.onnx", b"weights"),
                           (f"{model.top_dir}/tokens.txt", b"a 0\n"),
                           ("../escaped.txt", b"out"),
                           ("../../escaped.txt", b"further out")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar_fh.addfile(info, io.BytesIO(data))
    server.body = buffer.getvalue()
    monkeypatch.setitem(models.MODELS, "parakeet", dataclasses.replace(
        model, sha256=hashlib.sha256(server.body).hexdigest(), size_bytes=len(server.body)))
    person[1].append("y")
    assert cli.main(["models", "install"]) == 1
    err = capsys.readouterr().err
    assert "could not be unpacked" in err and "outside the destination" in err
    base = models.models_dir()
    assert not (base / "escaped.txt").exists()
    assert not (base.parent / "escaped.txt").exists()
    assert models.installed(models.MODELS["parakeet"]) is None and nothing_left()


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

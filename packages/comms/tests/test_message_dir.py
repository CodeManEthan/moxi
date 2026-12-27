"""Where message files go: the folder `message_dir.message_file_dir` names, the new file
the help and the refusals name in it, and its removal once the message is posted.

comms removes a file only where it lies directly in that folder, and only the one it
read."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_comms import api, cli, message_dir, message_file, module, paths
from moxi_comms.message_dir import PREFIX, message_file_dir, new_message_file

PLANNER = {"name": "planner", "scope": "proj-a"}
REVIEWER = "reviewer@proj-a"
SCRATCH = "MOXI_LAUNCHER_SCRATCH"
STAMP = "MOXI_COMMS_MESSAGE_FILE_DIR"
#: A folder name that needs quotes in a shell. No double quote: Windows takes none.
AWKWARD = "it's a dir"


@pytest.fixture
def reviewer(rig):
    return rig.shim(name="reviewer", scope="proj-a")


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    """The launcher's scratch folder of this process's launch."""
    made = tmp_path / "scratch"
    made.mkdir()
    monkeypatch.setenv(SCRATCH, str(made))
    return made


def write(path: Path, text: str = "hello there") -> Path:
    path.write_text(json.dumps({"mark": message_file.MARK, "text": text},
                               ensure_ascii=False), encoding="utf-8")
    return path


def send(rig, path, *more):
    return rig.cli(["send", "--posture", "none", REVIEWER, "--message-file", str(path),
                    *more], **PLANNER)


def bodies(rig) -> list[str]:
    return [m.content.split("\n", 1)[1] for m in rig.record.history(rig.names_channel)]


def help_of(verb: str) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), pytest.raises(SystemExit):
        cli.main([verb, "--help"])
    return out.getvalue()


def named_in(text: str) -> str:
    """The one new file a help or a refusal names, as it stands there."""
    found = set(re.findall(r"[^\s'\"]*" + PREFIX + r"[0-9a-f]{16}\.json", text))
    assert len(found) == 1, text
    return found.pop()


# ----------------------------------------------------------------------------- the folder

def test_the_dir_is_the_launchers_scratch_dir_else_comms_own(env, scratch):
    assert message_file_dir() == scratch == api.message_file_dir()
    assert message_file_dir({**os.environ, SCRATCH: ""}) == paths.message_files_dir()


@pytest.mark.parametrize("value", ["gone", "file", "link", "relative"])
def test_a_scratch_dir_that_is_no_real_dir_is_passed_over(env, tmp_path, value,
                                                                monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "real").mkdir()
    given = tmp_path / value
    if value == "file":
        given.write_text("x")
    elif value == "link":
        try:
            given.symlink_to(tmp_path / "real", target_is_directory=True)
        except OSError:
            pytest.skip("this account can't make links")
    elif value == "relative":
        given = Path("real")
    assert message_file_dir({**os.environ, SCRATCH: str(given)}) == \
        paths.message_files_dir()


def test_asking_makes_nothing_and_naming_makes_a_private_dir(env):
    own = message_file_dir()
    assert own == paths.message_files_dir() and not own.exists()
    new = new_message_file()
    assert new.outside and Path(new.path).parent == own and own.is_dir()
    assert not list(own.iterdir()), "naming a file writes none"
    from moxi import files

    assert files.is_private(own)


def test_the_stamp_means_the_working_dir(env, scratch):
    stamped = {**os.environ, STAMP: "cwd"}
    assert message_file_dir(stamped) is None
    new = new_message_file(stamped)
    assert not new.outside and Path(new.path).name == new.path


def test_the_launchers_variable_is_the_launchers_own():
    scratch_mod = pytest.importorskip("moxi_launcher.scratch")
    assert message_dir.LAUNCHER_SCRATCH_ENV == scratch_mod.SCRATCH_ENV == SCRATCH


def test_the_dir_is_declared_and_so_is_the_stamp():
    row = module.STORES["message-files"]
    assert (row["root"], row["path"], row["private"]) == ("cache", "message-files", True)
    assert STAMP in module.SESSION_ENV and STAMP in module.INTERNAL_ENV
    from moxi_comms.adapters import session

    assert STAMP not in session.stamped_env({STAMP: "cwd", "PATH": "/bin"}, name="inner")


def test_two_names_are_two_files(env):
    assert new_message_file().path != new_message_file().path


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "geteuid")
                    or os.geteuid() == 0, reason="needs a folder this account can't write")
def test_where_no_dir_can_be_made_the_name_is_one_for_the_working_dir(
        env, tmp_path, monkeypatch):
    shut = tmp_path / "shut"
    shut.mkdir(mode=0o500)
    monkeypatch.setenv("MOXI_COMMS_CACHE_HOME", str(shut / "cache"))
    assert not new_message_file().outside
    shown = help_of("send")
    assert "in the working folder" in shown and "delete yours after the send" in shown
    monkeypatch.setenv(SCRATCH, str(shut))
    assert not new_message_file().outside, "a scratch folder that can't be written"


def test_with_no_home_the_help_names_the_working_dir(env, monkeypatch):
    def nowhere(_env=None):
        raise RuntimeError("no home")

    monkeypatch.setattr(paths, "message_files_dir", nowhere)
    assert message_file_dir() is None
    assert "/" not in named_in(help_of("reply"))


def test_a_path_the_output_may_not_show_as_it_is_is_not_named(env, tmp_path, monkeypatch):
    made = tmp_path / "Привет"
    made.mkdir()
    monkeypatch.setenv(SCRATCH, str(made))
    assert new_message_file(encoding="utf-8").outside
    assert not new_message_file(encoding="cp1252").outside


# ------------------------------------------------------------------------------ the sweep

def aged(path: Path, age_s: float) -> Path:
    stamp = time.time() - age_s
    os.utime(path, (stamp, stamp))
    return path


def test_naming_a_file_removes_old_ones_comms_named_from_its_own_dir_alone(
        env, scratch, monkeypatch):
    name = f"{PREFIX}{'0a' * 8}.json"
    kept = aged(write(scratch / name), 10 * 86400)
    new_message_file()
    assert kept.exists(), "the launcher sweeps its own folder"
    monkeypatch.delenv(SCRATCH)
    own = Path(new_message_file().path).parent
    old = aged(write(own / name), 2 * 86400)
    young = aged(write(own / f"{PREFIX}{'1b' * 8}.json"), 3600)
    others = [aged(write(own / other), 2 * 86400)
              for other in ("message.json", f"{PREFIX}mine.json", f"{name}.bak")]
    inner_dir = own / f"{PREFIX}{'2c' * 8}.json"
    inner_dir.mkdir()
    aged(inner_dir, 2 * 86400)
    new_message_file()
    assert not old.exists()
    assert young.exists() and inner_dir.is_dir() and all(o.exists() for o in others)


@pytest.mark.parametrize("place", ["scratch", "scratch-via-link", "cache"])
def test_the_working_dir_is_never_used_for_automatic_removal(
        env, rig, reviewer, scratch, tmp_path, monkeypatch, place):
    work_dir = scratch
    if place == "scratch-via-link":
        alias = tmp_path / "alias"
        try:
            alias.symlink_to(scratch, target_is_directory=True)
        except OSError:
            pytest.skip("creating a directory symlink is unavailable")
        work_dir = alias
    if place == "cache":
        monkeypatch.delenv(SCRATCH)
        work_dir = Path(new_message_file().path).parent
    monkeypatch.chdir(work_dir)
    assert Path(named_in(help_of("send"))).parent == Path(".")
    draft = aged(write(Path.cwd() / f"{PREFIX}{'ef' * 8}.json"), 2 * 86400)
    assert send(rig, draft)[0] == 0
    assert draft.is_file()
    assert not new_message_file().outside and draft.is_file()


@pytest.mark.parametrize("place", ["scratch", "cache"])
def test_a_message_dir_below_the_working_dir_is_still_used(
        env, rig, reviewer, scratch, monkeypatch, place):
    if place == "cache":
        monkeypatch.delenv(SCRATCH)
    selected = Path(new_message_file().path).parent
    monkeypatch.chdir(selected.parent)
    draft = write(Path(named_in(help_of("send"))))
    assert draft.parent == selected
    assert send(rig, draft)[0] == 0
    assert not draft.exists()


# --------------------------------------------------------------- the help and the refusals

@pytest.mark.parametrize("verb", ["send", "reply"])
def test_the_help_names_a_new_file_outside_the_project_each_time(env, scratch, verb):
    first, second = help_of(verb), help_of(verb)
    assert Path(named_in(first)).parent == scratch
    assert named_in(first) != named_in(second)
    assert "\\" not in named_in(first)
    assert "Each message gets its own file" in first and "message-file folder" in first
    assert "write it into the working folder" not in " ".join(first.split())


def test_building_the_parser_or_another_verb_makes_no_dir(env, capsys):
    cli.build_parser()
    with pytest.raises(SystemExit):
        cli.main(["whois", "--help"])
    assert not paths.message_files_dir().exists()


def test_a_stamped_session_is_told_the_working_dir(env, scratch, monkeypatch, rig):
    monkeypatch.setenv(STAMP, "cwd")
    shown = help_of("send")
    assert "/" not in named_in(shown) and "delete yours after the send" in shown
    code, out = rig.cli(["send", "--posture", "none", REVIEWER, "--message-file", "-"],
                        **PLANNER)
    assert code == 2 and "in the working folder" in out and str(scratch) not in out, out


def test_a_refusal_names_a_new_file_there(rig, reviewer, scratch, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    code, out = send(rig, bad)
    assert code == 2 and Path(named_in(out)).parent == scratch, out


def test_a_refusal_names_a_replacement_without_sweeping_old_drafts(rig, reviewer, env):
    own = Path(new_message_file().path).parent
    refused = own / f"{PREFIX}{'01' * 8}.json"
    refused.write_text("{broken", encoding="utf-8")
    other = write(own / f"{PREFIX}{'02' * 8}.json")
    for draft in (refused, other):
        aged(draft, 2 * 86400)
    code, out = send(rig, refused)
    assert code == 2 and "isn't one JSON object" in out
    assert Path(named_in(out.removeprefix(f"--message-file {refused}: "))).parent == own
    assert refused.read_text(encoding="utf-8") == "{broken"
    assert other.is_file()
    help_of("send")
    assert not refused.exists() and not other.exists()


def test_a_refusal_quotes_the_path_for_a_shell(env, tmp_path, monkeypatch):
    made = tmp_path / AWKWARD
    made.mkdir()
    monkeypatch.setenv(SCRATCH, str(made))
    new = new_message_file()
    import shlex

    assert shlex.split(message_file.place_text(new).removeprefix("a new file, ")) == \
        [new.path]


# ---------------------------------------------------------------------------- the removal

@pytest.mark.parametrize("own", [False, True])
def test_a_sent_file_is_removed_and_said_so_before_the_last_line(
        rig, reviewer, scratch, monkeypatch, own):
    if own:
        monkeypatch.delenv(SCRATCH)
    path = write(Path(new_message_file().path))
    code, out = send(rig, path)
    assert code == 0 and not path.exists(), out
    lines = out.splitlines()
    assert lines[0] == cli.MESSAGE_FILE_REMOVED
    assert lines[-1].startswith("sent "), out
    assert bodies(rig) == ["hello there"]


def test_a_replys_file_is_removed_too(rig, reviewer, scratch):
    asked = rig.post_as(REVIEWER, ["planner@proj-a"], "which first?")
    path = write(scratch / "any-name.json")
    code, out = rig.cli(["reply", str(asked.id), "--message-file", str(path)], **PLANNER)
    assert code == 0 and not path.exists(), out


def test_a_relative_path_is_read_from_the_working_dir(rig, reviewer, scratch, tmp_path,
                                                         monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    kept = write(work / "m.json")
    code, out = send(rig, "m.json")
    assert code == 0 and kept.exists() and cli.MESSAGE_FILE_REMOVED not in out, out
    gone = write(scratch / "m.json")
    code, out = send(rig, os.path.join("..", "scratch", "m.json"))
    assert code == 0 and not gone.exists(), out


def test_a_file_anywhere_else_stays(rig, reviewer, scratch, tmp_path, monkeypatch):
    deeper = scratch / "below"
    deeper.mkdir()
    others = [write(deeper / "m.json"), write(tmp_path / "m.json")]
    for path in others:
        code, out = send(rig, path)
        assert code == 0 and path.exists() and "message file" not in out, out
    monkeypatch.setenv(STAMP, "cwd")
    stamped = write(scratch / "m.json")
    code, out = send(rig, stamped)
    assert code == 0 and stamped.exists(), out


def test_a_link_and_what_it_names_stay(rig, reviewer, scratch, tmp_path):
    target = write(tmp_path / "real.json")
    link = scratch / "m.json"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("this account can't make links")
    code, out = send(rig, link)
    assert code == 0 and link.is_symlink() and target.exists(), out


def test_nothing_is_removed_after_a_check_or_a_refusal(rig, reviewer, scratch):
    path = write(scratch / "m.json")
    code, out = send(rig, path, "--check")
    assert code == 0 and path.exists() and cli.MESSAGE_FILE_REMOVED not in out, out
    code, out = rig.cli(["send", REVIEWER, "--message-file", str(path)], **PLANNER)
    assert code == 2 and path.exists(), out
    assert bodies(rig) == []


@pytest.mark.parametrize("outcome", ["unknown", "failed", "offline"])
def test_nothing_is_removed_after_an_outcome_comms_cant_tell(rig, reviewer, scratch,
                                                             monkeypatch, outcome):
    from moxi_comms import sending

    path = write(scratch / "m.json")
    result = sending.SendResult(outcome=outcome, code=1)
    monkeypatch.setattr(sending, "run", lambda *_a, **_k: result)
    code, out = send(rig, path)
    assert code == 1 and path.exists() and out == "", out


@pytest.mark.parametrize("how", ["swapped", "rewritten"])
def test_a_file_put_in_its_place_meanwhile_stays(rig, reviewer, scratch, monkeypatch, how):
    from moxi_comms import sending

    path = write(scratch / "m.json", "first")
    run = sending.run

    def then_change(*args, **kwargs):
        result = run(*args, **kwargs)
        if how == "swapped":
            os.replace(write(scratch / "other.json", "again"), path)
        else:
            write(path, "a second message")
        return result

    monkeypatch.setattr(sending, "run", then_change)
    code, out = send(rig, path)
    assert code == 0 and path.exists() and "message file" not in out, out
    assert bodies(rig) == ["first"]


def test_a_removal_that_fails_is_one_note_and_the_send_stands(rig, reviewer, scratch,
                                                              monkeypatch):
    path = write(scratch / "m.json")

    def refuse(_step):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(message_dir, "files", SimpleNamespace(
        private_dir=message_dir.files.private_dir, windows_retry=refuse))
    code, out = send(rig, path)
    assert code == 0 and path.exists(), out
    assert out.count("NOTE: ") == 1 and "Permission denied" in out.splitlines()[0]
    assert out.splitlines()[-1].startswith("sent ")


@pytest.mark.parametrize("case", ["first-attempt", "retry", "another-draft"])
def test_a_draft_replaced_after_the_identity_check_is_preserved(
        rig, reviewer, scratch, monkeypatch, case):
    path = write(scratch / "m.json", "sent")
    next_draft = write(scratch / "next.json", "unsent")
    attempts = []

    def replace_then_run(step):
        if not attempts:
            attempts.append(step)
            if case == "retry":
                def sharing_violation(*_args, **_kwargs):
                    raise PermissionError("file is in use")

                with monkeypatch.context() as patch:
                    patch.setattr(os, "unlink", sharing_violation)
                    patch.setattr(os, "rename", sharing_violation)
                    patch.setattr(os, "replace", sharing_violation)
                    with pytest.raises(PermissionError, match="file is in use"):
                        step()
            os.replace(next_draft, path)
            result = step()
            if case == "another-draft":
                write(path, "newer")
            return result
        return step()

    monkeypatch.setattr(message_dir, "files", SimpleNamespace(
        private_dir=message_dir.files.private_dir, windows_retry=replace_then_run))
    code, out = send(rig, path)
    assert code == 0 and path.exists(), out
    if case == "another-draft":
        assert message_file.read(path).text == "newer"
        kept, = scratch.glob(".comms-sent-*/m.json")
        assert message_file.read(kept).text == "unsent"
        assert str(kept) in out
    else:
        assert message_file.read(path).text == "unsent"
    assert bodies(rig) == ["sent"]


def test_a_file_without_a_reliable_identity_stays(scratch, monkeypatch):
    draft = write(scratch / "m.json")
    info = draft.stat()
    identity = (0, 0, info.st_size, info.st_mtime_ns)
    monkeypatch.setattr(message_dir, "identity_of", lambda _info: identity)
    assert message_dir.remove_sent(draft, identity) is False
    assert draft.is_file()


def test_two_sessions_with_comms_own_dir_keep_their_files_apart(rig, reviewer, env):
    mine, theirs = (write(Path(new_message_file().path), text)
                    for text in ("mine", "theirs"))
    code, out = send(rig, mine)
    assert code == 0 and not mine.exists() and theirs.exists(), out
    new_message_file()
    code, out = send(rig, theirs)
    assert code == 0 and not theirs.exists(), out
    assert bodies(rig) == ["mine", "theirs"]


# ----------------------------------------------------------------------- the copied example

def git_bash() -> str | None:
    """A bash that reads this system's own paths: on Windows Git's, never WSL's."""
    if sys.platform != "win32":
        return shutil.which("bash")
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        found = Path(os.environ.get(key) or "") / "Git" / "bin" / "bash.exe"
        if found.is_file():
            return str(found)
    return None


@pytest.mark.parametrize("dir_name", ["plain", AWKWARD])
def test_the_helps_here_document_runs_as_it_is_copied(rig, reviewer, tmp_path, monkeypatch,
                                                      dir_name):
    bash = git_bash()
    if bash is None:
        pytest.skip("no bash here")
    made = tmp_path / dir_name
    made.mkdir()
    monkeypatch.setenv(SCRATCH, str(made))
    lines = help_of("send").splitlines()
    start = next(k for k, line in enumerate(lines) if line.startswith("cat > "))
    end = lines.index("EOF", start)
    script = "\n".join(lines[start:end + 1]) + "\n"
    ran = subprocess.run([bash, "-s"], input=script.encode("utf-8"), cwd=tmp_path,
                         capture_output=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    (path,) = made.iterdir()
    command = lines[end + 1]
    assert command.startswith("moxi comms send NAME --posture none --message-file ")
    import shlex

    assert Path(shlex.split(command)[-1]) == path
    code, out = send(rig, shlex.split(command)[-1])
    assert code == 0 and "said: Yes, B first." in out, out
    assert bodies(rig)[0].startswith("They said yes to B.")
    assert list(made.iterdir()) == []

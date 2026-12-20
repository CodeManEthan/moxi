"""The starter reader gives the command a starter hands on, reading words only."""

from __future__ import annotations

import shlex

import pytest

from moxi_launcher import starters


def handed(command):
    words = shlex.split(command)
    return starters._starter_command(starters._program(words[0]), words[1:])


# Each starter with one command it hands on, and the words it hands on (None: none it
# gives as words).
STARTER_CASES = {
    "tmux": ("tmux new-window agy", ["agy"]),
    "screen": ("screen agy", ["agy"]),
    "zellij": ("zellij run -- agy", ["agy"]),
    "systemd-run": ("systemd-run --user agy", ["agy"]),
    "ssh": ("ssh host agy", ["agy"]),
    "script": ("script -c agy transcript", ["agy"]),
    "at": ("at now <<EOF\nagy\nEOF", None),
    "batch": ("batch <<EOF\nagy\nEOF", None),
    "watch": ("watch agy", ["agy"]),
    "xargs": ("xargs agy", ["agy"]),
    "parallel": ("parallel agy", ["agy"]),
    "flock": ("flock lock agy", ["agy"]),
    "su": ("su -c agy", ["agy"]),
    "runuser": ("runuser somebody -c agy", ["agy"]),
    "machinectl": ("machinectl shell somebody@.host agy", ["agy"]),
    "distrobox": ("distrobox enter box -- agy", ["agy"]),
    "toolbox": ("toolbox run agy", ["agy"]),
    "wsl": ("wsl -- agy", ["agy"]),
    "find": (r"find . -exec agy {} \;", ["agy", "{}", ";"]),
    "uv": ("uv run agy", ["agy"]),
    "uvx": ("uvx agy", ["agy"]),
    "npx": ("npx agy", ["agy"]),
    "pipx": ("pipx run agy", ["agy"]),
    "nix": ("nix run agy", ["agy"]),
    "flatpak": ("flatpak run agy", ["agy"]),
    "ionice": ("ionice agy", ["agy"]),
    "taskset": ("taskset 0x1 agy", ["agy"]),
    "chrt": ("chrt 10 agy", ["agy"]),
    "prlimit": ("prlimit agy", ["agy"]),
    "cpulimit": ("cpulimit -l 50 agy", ["agy"]),
    "unshare": ("unshare agy", ["agy"]),
    "firejail": ("firejail agy", ["agy"]),
    "caffeinate": ("caffeinate agy", ["agy"]),
    "x-terminal-emulator": ("x-terminal-emulator -e agy", ["agy"]),
    "gnome-terminal": ("gnome-terminal -- agy", ["agy"]),
    "ptyxis": ("ptyxis -- agy", ["agy"]),
    "kgx": ("kgx -- agy", ["agy"]),
    "konsole": ("konsole -e agy", ["agy"]),
    "xterm": ("xterm -e agy", ["agy"]),
    "kitty": ("kitty agy", ["agy"]),
    "alacritty": ("alacritty -e agy", ["agy"]),
    "wezterm": ("wezterm -e agy", ["agy"]),
    "foot": ("foot agy", ["agy"]),
    "tilix": ("tilix -e agy", ["agy"]),
    "terminator": ("terminator -x agy", ["agy"]),
    "xfce4-terminal": ("xfce4-terminal -x agy", ["agy"]),
    "osascript": ('osascript -e \'do shell script "agy"\'', None),
    "start": ("start agy", ["agy"]),
    "wt": ("wt agy", ["agy"]),
    "start-process": ("Start-Process agy", ["agy"]),
}


def test_every_starter_has_a_read_example():
    assert STARTER_CASES.keys() == starters.STARTERS.keys()


def test_every_starter_and_tmux_verb_has_one_disjoint_option_table():
    assert starters._STARTER_OPTIONS.keys() == starters.STARTERS.keys()
    assert starters._TMUX_OPTIONS.keys() == set(starters.STARTERS["tmux"])
    for table in (*starters._STARTER_OPTIONS.values(),
                  *starters._TMUX_OPTIONS.values()):
        assert table.no_value.isdisjoint(table.required_value)
        assert table.no_value.isdisjoint(table.optional_attached_value)
        assert table.required_value.isdisjoint(table.optional_attached_value)


@pytest.mark.parametrize("command,words", STARTER_CASES.values(), ids=STARTER_CASES.keys())
def test_every_starter_form_hands_on_its_command(command, words):
    assert handed(command) == words


@pytest.mark.parametrize("command,words", {
    "tmux new-window -d agy": ["agy"],
    "tmux split-window -d agy": ["agy"],
    "tmux new-session -d -s demo agy": ["agy"],
    'tmux new-window -d "moxi launcher run --harness antigravity"':
        ["moxi launcher run --harness antigravity"],
    "ssh -t host agy": ["agy"],
    "ssh -t -p 2222 host agy": ["agy"],
    "ssh -tp2222 host agy": ["agy"],
    "caffeinate -i agy": ["agy"],
    "taskset -c 0 agy": ["agy"],
    "taskset -c0 agy": ["agy"],
    "runuser -u somebody -- agy": ["agy"],
}.items())
def test_starter_options_leave_the_handed_command_visible(command, words):
    assert handed(command) == words


@pytest.mark.parametrize("command", [
    "tmux new-window -d echo agy",
    "tmux new-session -d -s demo echo agy",
    "ssh -t host echo agy",
    "ssh -t -p 2222 host echo agy",
    "ssh -tp2222 host echo agy",
    "caffeinate -i echo agy",
    "taskset -c 0 echo agy",
    "taskset -c0 echo agy",
    "runuser -u somebody -- echo agy",
])
def test_every_word_after_a_starter_s_options_is_handed_on(command):
    assert handed(command) == ["echo", "agy"]


@pytest.mark.parametrize("command", [
    "tmux new-session -ds demo agy",
    "tmux new-window -dn demo agy",
    "tmux new-window -dt demo agy",
    "ssh -tp 2222 host agy",
    "systemd-run -u demo agy",
    "unshare --user agy",
])
def test_starter_option_boundaries_keep_the_command_visible(command):
    assert handed(command) == ["agy"]


@pytest.mark.parametrize("ordinary,valued,cluster", [
    ("tmux new-session echo agy", "tmux new-session -s demo agy",
     "tmux new-session -ds demo agy"),
    ("ssh host echo agy", "ssh -p 2222 host agy", "ssh -tp 2222 host agy"),
    ("systemd-run echo agy", "systemd-run -u demo agy", "systemd-run -qu demo agy"),
    ("unshare echo agy", "unshare --root /tmp agy", "unshare -fr agy"),
], ids=("tmux", "ssh", "systemd-run", "unshare"))
def test_plain_valued_and_clustered_options_are_read_past(ordinary, valued, cluster):
    assert handed(ordinary) == ["echo", "agy"]
    assert handed(valued) == ["agy"]
    assert handed(cluster) == ["agy"]


@pytest.mark.parametrize("command,words", {
    "su somebody -c agy": ["agy"],
    "su somebody -c 'echo agy'": ["echo agy"],
    "su somebody -cagy": ["agy"],
    "su somebody -c'echo agy'": ["echo agy"],
    "unshare -UrS 0 agy": ["agy"],
    "unshare -UrS 0 echo agy": ["echo", "agy"],
    "xargs --replace agy": ["agy"],
    "xargs --replace echo agy": ["echo", "agy"],
    "watch -t echo agy": ["echo", "agy"],
    "flock -n /scratch/lock echo agy": ["echo", "agy"],
    "flock /scratch/lock -c agy": ["agy"],
    "flock /scratch/lock -c 'echo agy'": ["echo agy"],
    "screen -dmS demo echo agy": ["echo", "agy"],
    "script -cagy transcript": ["agy"],
    "script -c'echo agy' transcript": ["echo agy"],
    "runuser somebody --session-command=agy": ["agy"],
    "runuser somebody --session-command='echo agy'": ["echo agy"],
}.items())
def test_manual_option_forms_hand_on_their_command(command, words):
    assert handed(command) == words


@pytest.mark.parametrize("namespace", ["m", "u", "i", "n", "p", "U", "C", "T"])
def test_each_unshare_namespace_spelling_is_read_past(namespace):
    assert handed(f"unshare -{namespace}S 0 agy") == ["agy"]
    assert handed(f"unshare -{namespace}S 0 echo agy") == ["echo", "agy"]


@pytest.mark.parametrize("option", [
    "--eof", "-e", "--replace", "-i", "-l",
])
def test_each_xargs_optional_value_spelling_is_read_past(option):
    assert handed(f"xargs {option} agy") == ["agy"]
    assert handed(f"xargs {option} echo agy") == ["echo", "agy"]


@pytest.mark.parametrize("command,words", {
    "prlimit --nofile agy": ["agy"],
    "prlimit --nofile echo agy": ["echo", "agy"],
    "prlimit -n agy": ["agy"],
    "prlimit -n echo agy": ["echo", "agy"],
    "uv run -m agy": ["agy"],
    "uv run -m echo agy": ["echo", "agy"],
    "uv run -s agy": ["agy"],
    "uv run -s echo agy": ["echo", "agy"],
    "npx -c agy": ["agy"],
    "npx -c 'echo agy'": ["echo agy"],
    "flatpak run --command agy app.example": ["agy"],
    "flatpak run --command echo app.example agy": ["echo"],
    "flatpak run --command=agy app.example": ["agy"],
    "flatpak run --command=echo app.example agy": ["echo"],
    "firejail --appimage agy": ["agy"],
    "firejail --appimage echo agy": ["echo", "agy"],
    "firejail --private agy": ["agy"],
    "firejail --private echo agy": ["echo", "agy"],
}.items())
def test_words_around_manual_options_are_read(command, words):
    assert handed(command) == words


@pytest.mark.parametrize("command,words", {
    "su somebody -c agy": ["agy"],
    "unshare -UrS 0 agy": ["agy"],
    "xargs --replace agy": ["agy"],
    "flock /scratch/lock agy -c echo": ["echo"],
    "npx agy -c echo": ["echo"],
    "su somebody -lc agy": ["somebody", "-lc", "agy"],
    "su -c echo somebody -c agy": ["echo"],
    "su --command=echo somebody --command=agy": ["echo"],
    "xargs --max-lines agy": None,
    "foot -m agy": None,
    "taskset -c -- 0 agy": ["0", "agy"],
    "taskset --cpu-list -- 0 agy": ["0", "agy"],
    "nix run --arg x 1 agy": ["1", "agy"],
    "nix run --override-flake x y agy": ["y", "agy"],
}.items())
def test_command_options_anywhere_and_operand_counts_are_read(command, words):
    assert handed(command) == words


@pytest.mark.parametrize("command,words", {
    "tmux new-session vim": ["vim"],
    "ssh host ls": ["ls"],
    "watch -n1 date": ["date"],
    "xargs echo": ["echo"],
    "su somebody -c id": ["id"],
}.items())
def test_ordinary_starter_commands_are_handed_on(command, words):
    assert handed(command) == words


@pytest.mark.parametrize("command,words", {
    "watch echo agy": ["echo", "agy"],
    "flock /l echo -c agy": ["agy"],
    "npx echo -c agy": ["agy"],
    "xargs -0 echo agy": None,
    "flatpak run app --command=agy": ["agy"],
    "uv run pytest -k antigravity": ["pytest", "-k", "antigravity"],
    "watch --unknown /usr/bin/AGY.EXE": None,
}.items())
def test_starters_read_only_the_options_their_tables_name(command, words):
    assert handed(command) == words


@pytest.mark.parametrize("word,program", [
    ("/usr/local/bin/AGY.EXE", "agy"),
    ("antigravity.cmd", "antigravity"),
    (r"C:\Tools\Start-Process.ps1", "start-process"),
    ("tmux", "tmux"),
])
def test_a_command_word_s_program_is_its_last_part_without_a_suffix(word, program):
    assert starters._program(word) == program


def test_a_program_that_is_no_starter_hands_on_nothing():
    assert handed("echo agy") is None
    assert handed("tmux list-sessions") is None

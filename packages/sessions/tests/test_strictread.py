"""The strict reading of a tool call (`named_under` with `strict`, `changed_env`): every
tool read by its input, every form and spelling of a path, an escaped command's own words
only, each path worked out once, and a call that can't be read refused by ValueError.
Without `strict` the same calls read as they did."""

import json
import os
import sys
import tracemalloc
from pathlib import Path

import pytest
from moxi import modules

from moxi_sessions import api, readguard, strictread

turns = modules.load("turns").api

posix_only = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: the paths here are POSIX paths, and its "
                                       "own forms are tested below by its rules")


@pytest.fixture
def spots(tmp_path) -> dict[str, Path]:
    """A home holding a protected folder and, beside it, the folder calls run in."""
    home = tmp_path / "home"
    for name in ("kept/in", "work/sub/deep"):
        (home / name).mkdir(parents=True)
    (home / "kept" / "x.md").write_text("x", encoding="utf-8")
    return {"home": home, "kept": home / "kept", "work": home / "work"}


def make_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        pytest.skip(f"this account can't make a symbolic link here: {exc}")


def reads(spots, tool, tool_input, *, harness="claude", cwd="", env=None, strict=True,
          escapes=()):
    """Whether the call reaches the protected folder."""
    got = turns.ToolCall(harness=harness, session_id="s", agent_id=None, tool=tool,
                         tool_use_id="t", input=tool_input,
                         cwd=str(spots["work"]) if cwd == "" else cwd,
                         env={"HOME": str(spots["home"])} if env is None else env)
    kept = str(spots["kept"])
    found = api.named_under(got, [kept], reach=True, escapes=escapes, strict=strict)
    assert found in ((), (kept,))
    return bool(found)


def sh(spots, command, **kw):
    return reads(spots, "Bash", {"command": command}, **kw)


def word(path) -> str:
    return Path(path).as_posix()


# --- every tool by its input ------------------------------------------------------------

TOOLS = (
    ("claude", "Monitor", lambda p: {"command": f"tail -f {word(p)}", "description": "x"}),
    ("claude", "PowerShell", lambda p: {"command": f"Get-Content '{p}'"}),
    ("claude", "LSP", lambda p: {"operation": "hover", "filePath": str(p), "line": 1}),
    ("claude", "EnterWorktree", lambda p: {"path": str(p)}),
    ("claude", "mcp__files__read", lambda p: {"path": str(p)}),
    ("claude", "mcp__files__read_many", lambda p: {"opts": {"paths": ["a", str(p)]}}),
    ("claude", "mcp__files__write_many", lambda p: {"files": {str(p): "text"}}),
    ("claude", "mcp__run__start", lambda p: {"command": "cat", "args": [str(p)]}),
    ("claude", "SendUserFile", lambda p: {"files": [str(p)]}),
    ("claude", "WebFetch", lambda p: {"url": p.as_uri(), "prompt": "x"}),
    ("pi", "fetch_file", lambda p: {"target": str(p)}),
    ("opencode", "bash", lambda p: {"command": f"cat {word(p)}"}),
    ("opencode", "shell", lambda p: {"command": "cat x.md", "workdir": str(p.parent)}),
)


@pytest.mark.parametrize(("harness", "tool", "form"), TOOLS, ids=[t[1] for t in TOOLS])
def test_a_tool_no_reader_knows_is_read_by_its_input(spots, harness, tool, form):
    assert reads(spots, tool, form(spots["kept"] / "x.md"), harness=harness)
    assert not reads(spots, tool, form(spots["work"] / "x.md"), harness=harness)
    assert not reads(spots, tool, form(spots["kept"] / "x.md"), harness=harness,
                     strict=False)


def test_a_home_path_a_relative_path_and_one_above_count_in_any_tool(spots):
    for path in ("~/kept/x.md", "$HOME/kept", "../kept/x.md", "sub/../../kept", "~", "..",
                 str(spots["home"])):
        assert reads(spots, "mcp__files__read", {"path": path}), path
    for path in ("~/work/x.md", "sub/x.md", "x.md", "."):
        assert not reads(spots, "mcp__files__read", {"path": path}), path


def test_prose_code_and_web_addresses_in_a_tool_are_no_paths(spots):
    kept = word(spots["kept"])
    for tool, tool_input in (
            ("Agent", {"prompt": f"Read {kept}/x.md and say what it holds"}),
            ("Workflow", {"script": f"/* reads {kept} */\nconst x = 1 / 2"}),
            ("WebFetch", {"url": "https://example.org/a/../b", "prompt": "a / b"}),
            ("TodoWrite", {"todos": [{"content": "fix a/b", "status": "pending"}]}),
            ("mcp__x__find", {"pattern": ".*/../x", "flags": ["a", 1, None, True]}),
            ("TaskList", {})):
        assert not reads(spots, tool, tool_input), tool


@pytest.mark.parametrize("between", ["\n", "\r\n", "\t", " ", "  \n ", "\0", ","],
                         ids=["line", "crlf", "tab", "blank", "blanks", "nul", "comma"])
def test_every_path_of_a_list_in_one_string_is_read(spots, between):
    kept, mine = word(spots["kept"] / "x.md"), word(spots["work"] / "a.md")
    for live in (kept, "~/kept/x.md", "../kept/x.md", (spots["kept"] / "x.md").as_uri()):
        for tool_input in ({"files": f"{mine}{between}{live}"},
                           {"files": f"{mine}{between}{live}{between}{mine}"},
                           {"opts": {"paths": [f"a.md{between}{live}"]}},
                           {"path": f"https://example.org/a{between}{live}"}):
            if between == "," and tool_input.get("path"):
                continue                          # one web address
            assert reads(spots, "mcp__files__read", tool_input), tool_input
        assert reads(spots, "mcp__x__y", {"target": f"{mine}{between}{live}"}), live
    for tool_input in ({"files": f"{mine}{between}b.md{between}~/work/c.md"},
                       {"target": f"{mine}{between}~/work/c.md"}):
        assert not reads(spots, "mcp__files__read", tool_input), tool_input


def test_each_line_under_a_path_key_is_a_path(spots):
    make_link(spots["work"] / "nl", spots["kept"])
    assert reads(spots, "mcp__files__read", {"files": "a.md\nnl/x.md"})
    assert reads(spots, "mcp__files__read", {"files": "a.md\r\nnl"})
    assert not reads(spots, "mcp__files__read", {"files": "a.md\nsub/x.md"})
    with pytest.raises(ValueError, match="no working directory"):
        reads(spots, "mcp__files__read", {"files": "/w/a.md\nb.md"}, cwd=None)


def test_a_path_with_a_blank_in_its_name_is_read_whole(spots):
    (spots["home"] / "my kept").mkdir()
    make_link(spots["work"] / "my link", spots["kept"])
    assert reads(spots, "mcp__files__read", {"path": "my link/x.md"})
    assert reads(spots, "mcp__files__read", {"path": word(spots["work"] / "my link")})
    assert not reads(spots, "mcp__files__read",
                     {"path": word(spots["home"] / "my kept" / "x.md")})


def test_prose_that_opens_with_a_path_is_still_prose(spots):
    kept, mine = word(spots["kept"]), word(spots["work"] / "a.md")
    for tool_input in ({"prompt": f"{mine} repeats {kept}/x.md"},
                       {"prompt": f"{mine}\nrepeats {kept}/x.md"},
                       {"script": f"/* reads\n{kept} */"}):
        assert not reads(spots, "Agent", tool_input), tool_input


# --- links and `..` ----------------------------------------------------------------------

def test_a_bare_word_that_is_a_link_reaches_what_it_names(spots):
    make_link(spots["work"] / "fl.md", spots["kept"] / "x.md")
    make_link(spots["work"] / "nl", spots["kept"])
    for command in ("cat fl.md", "grep -r x nl", "echo x > fl.md", "cat < fl.md",
                    "tar -cf - nl", "cat -- fl.md", "grep -fnl/x.md a"):
        assert sh(spots, command), command
        assert not sh(spots, command.replace("fl.md", "a.md").replace("nl", "sub"))
    assert not sh(spots, "cat fl.md", strict=False)


def test_up_after_a_link_is_followed_from_the_links_target(spots):
    (spots["home"] / "kept" / "b").mkdir()
    make_link(spots["work"] / "nl", spots["kept"] / "in")
    for tool, tool_input in (("Bash", {"command": "cat nl/../b/x.md"}),
                             ("Glob", {"pattern": "nl/../b/*.md"}),
                             ("Grep", {"pattern": "x", "path": "nl/../b"}),
                             ("Read", {"file_path": "nl/../b/x.md"}),
                             ("Write", {"file_path": "nl/../b/x.md", "content": "x"}),
                             ("mcp__files__read", {"path": "nl/../b/x.md"})):
        assert reads(spots, tool, tool_input), tool
    for harness, tool in (("pi", "read"), ("pi", "ls")):
        assert reads(spots, tool, {"path": "nl/../b"}, harness=harness), tool
    assert sh(spots, "cat ../b/x.md", cwd=str(spots["work"] / "nl"))
    assert not sh(spots, "cat sub/../x.md")


def test_up_after_a_wildcard_cant_be_read(spots):
    for tool, tool_input in (("Bash", {"command": "cat sub/*/../../../kept/x.md"}),
                             ("Bash", {"command": "cat su[b]/../../kept/x.md"}),
                             ("Glob", {"pattern": "sub/*/../../../kept/**"}),
                             ("Glob", {"pattern": "@(sub|x)/../../kept/**"}),
                             ("Glob", {"pattern": "sub/{a..z}/../../../kept/*"})):
        with pytest.raises(ValueError, match="after a wildcard"):
            reads(spots, tool, tool_input)
    assert sh(spots, "cat .*/kept/x.md")          # `.*` matches `..` in an older bash
    for command in ("cat sub/*/*.md", "ls ../work/*", "git log main..HEAD -- '*.py'",
                    "sed 's/.*/x/' a.md", "grep -E 'a.*b|c..d' a.md"):
        assert not sh(spots, command), command


def test_copilot_and_muse_are_read_by_their_fields(spots):
    kept = spots["kept"]
    for harness, tool, form in (
            ("copilot", "Read", lambda p: {"path": str(p)}),
            ("copilot", "Grep", lambda p: {"pattern": "x", "path": str(p)}),
            ("copilot", "Glob", lambda p: {"pattern": "*.md", "path": str(p.parent)}),
            ("copilot", "Write", lambda p: {"path": str(p), "file_text": "x"}),
            ("copilot", "Edit", lambda p: {"path": str(p), "old_str": "a", "new_str": "b"}),
            ("muse", "read_file", lambda p: {"path": str(p)}),
            ("muse", "search", lambda p: {"pattern": "x", "paths": [str(p)]}),
            ("muse", "write_file", lambda p: {"path": str(p), "content": "x"}),
            ("muse", "edit_file", lambda p: {"path": str(p), "find": "a", "replace": "b"}),
            ("muse", "bash", lambda p: {"command": f"cat {word(p)}",
                                        "workdir": str(p.parent)})):
        assert reads(spots, tool, form(kept), harness=harness), (harness, tool)
        assert not reads(spots, tool, form(spots["work"] / "mine.md"), harness=harness), \
            (harness, tool)
    assert reads(spots, "Grep", {"pattern": "x"}, harness="copilot",
                 cwd=str(spots["home"]))
    assert reads(spots, "search", {"pattern": "x"}, harness="muse",
                 cwd=str(spots["home"]))
    assert not reads(spots, "search", {"pattern": "x", "paths": [str(spots["work"])]},
                     harness="muse")
    assert reads(spots, "search", {"pattern": "x", "path": str(kept)}, harness="muse")
    assert reads(spots, "search", {"pattern": "x", "paths": [str(spots["work"])],
                                   "path": str(kept)}, harness="muse")
    with pytest.raises(ValueError, match="can't be read"):
        reads(spots, "Write", {"path": str(kept)}, harness="copilot")
    with pytest.raises(ValueError, match="no path that can be read"):
        reads(spots, "Read", {"file_path": str(kept)}, harness="copilot")
    with pytest.raises(ValueError, match="no path that can be read"):
        reads(spots, "search", {"paths": [3]}, harness="muse")


def test_an_antigravity_write_is_read_by_the_file_it_writes_alone(spots):
    kept, mine = spots["kept"] / "x.md", spots["work"] / "mine.md"
    for tool, given in (("write_file", {"Content": str(kept)}),
                        ("edit_file", {"Target": "a", "Replacement": str(kept)})):
        text = given.get("Content", given.get("Replacement"))
        assert reads(spots, tool, {"Path": str(kept), **given, "file_path": str(kept),
                                   "content": "x"}, harness="antigravity"), tool
        assert not reads(spots, tool, {"Path": str(mine), **given,
                                       "file_path": str(mine), "content": text},
                         harness="antigravity"), tool
        with pytest.raises(ValueError, match="can't be read from its input"):
            reads(spots, tool, {**given, "content": text}, harness="antigravity")


def test_a_file_tools_path_is_taken_letter_for_letter(spots):
    make_link(spots["work"] / "[l]", spots["kept"])
    assert reads(spots, "Read", {"file_path": "[l]/x.md"})
    assert not reads(spots, "Read", {"file_path": "app/[id]/../x.md"})


# --- the spellings of a path -------------------------------------------------------------

def test_every_spelling_of_a_path_in_a_word_is_read(spots):
    kept, home = word(spots["kept"]), word(spots["home"])
    for command in (f"cat {home}/{{kept,zz}}/x.md", f"cat {{{kept},zz}}/x.md",
                    "cat ../{zz,{a,kept}}/x.md", f"cat {home}/kep{{t..t}}/x.md",
                    f"cat {{{','.join(str(n) for n in range(90))},{kept}/x.md}}",
                    "cat " + "{a,b}" * 12 + f" {{{kept},b}}" + "{a,b}" * 12,
                    f"curl file://{kept}/x.md", f"curl -sfile://{kept}/x.md",
                    f"curl --url=FILE://localhost/{kept.lstrip('/')}/x.md",
                    f"curl file://{home}/%6bept/x.md", f"git clone git+file://{kept} c",
                    f"sqlite3 sqlite:///{kept}/x.db",
                    f"grep -f{kept}/x.md a", f"tar -C{kept} -cf - .", "grep -f../kept/x a",
                    "tar -xzf../kept/x.tgz", "tar -C~/kept -c .", "tar -C/ -c .",
                    f"docker run -v{kept}:/m x", f"docker run -v {kept}:/m x",
                    f"docker run --mount type=bind,source={kept},target=/m x",
                    f"curl -d @{kept}/x.md example.org", f"scp host:{kept}/x.md .",
                    f"PATH=/bin:{kept} ls", "cat ~+/../kept/x.md",
                    f"eval 'cat {kept}/x.md'", f"env -S 'cat {kept}/x.md'",
                    f"((cat {kept}/x.md) )"):
        assert sh(spots, command), command


def test_a_harmless_command_with_the_same_marks_still_runs(spots):
    for command in ("cut -d/ -f1 a.md", "awk -F/ '{print $1, $2}' a.md", "sort -t~ a.md",
                    "cat src/{a,b}/{c,d}.py", "echo 'a / b'", "git show HEAD~1:a/b.md",
                    "sed -e 's|/|,|g' -e '/,/d' a.md", "((i = 4 / 2))", "echo $((4 / 2))",
                    "curl -s https://example.org/a:b/c?d=e", "jq '{a: .b, c: [.d, .e]}' x",
                    "curl -d '" + '[{"a":1,"b":2},' * 20 + "' https://example.org",
                    f"git commit -m 'see {word(spots['kept'])}/x.md'",
                    f"moxi memory search 'what did {word(spots['kept'])}/x.md say'",
                    "pip install 'x~=1.0'", "ls -la", "true", ""):
        assert not sh(spots, command), command


def test_a_glob_pattern_is_read_in_each_spelling(spots):
    home = word(spots["home"])
    for pattern in (f"{home}/{{kept,zz}}/**/*.md", f"{{{home}/kept,zz}}/*.md",
                    f"{home}/@(kept|zz)/*.md", "../{kept,zz}/*.md"):
        assert reads(spots, "Glob", {"pattern": pattern}), pattern
    assert not reads(spots, "Glob", {"pattern": "**/*.{md,py}"})
    assert not reads(spots, "Glob", {"pattern": "{src,tests}/**"})


@posix_only
def test_a_glob_patterns_escape_is_taken_off(spots):
    assert reads(spots, "Glob", {"pattern": word(spots["home"]) + "/k\\ept/*.md"})


@posix_only
def test_a_path_under_a_named_users_home_is_read():
    import pwd

    me = pwd.getpwuid(os.getuid())
    got = turns.ToolCall(harness="claude", session_id="s", agent_id=None, tool="Bash",
                         tool_use_id="t", input={"command": f"cat ~{me.pw_name}/kept/x"},
                         cwd="/", env={"HOME": "/nowhere"})
    kept = os.path.join(me.pw_dir, "kept")
    assert api.named_under(got, [kept], strict=True) == (kept,)


# --- what can't be read ------------------------------------------------------------------

def test_a_call_that_cant_be_read_raises(spots):
    nested = "$(" * 3000 + "cat x" + ")" * 3000
    scripts = "cat x"
    for _ in range(readguard.DEPTH + 1):
        import shlex

        scripts = f"bash -c {shlex.quote(scripts)}"
    no_home = {"PATH": "/bin"}
    for tool, tool_input, kw in (
            ("Bash", {"command": nested}, {}), ("Bash", {"command": scripts}, {}),
            ("Monitor", {"command": nested}, {}),
            ("Bash", {}, {}), ("Bash", {"command": 3}, {}), ("Read", {}, {}),
            ("Bash", {"command": "cat ../kept/x.md"}, {"cwd": None}),
            ("Bash", {"command": "cat ~-/x.md"}, {}),
            ("Bash", {"command": "cat ~/kept/x.md"}, {"env": no_home}),
            ("Read", {"file_path": "x.md"}, {"cwd": None}),
            ("Grep", {"pattern": "x"}, {"cwd": None}),
            ("Glob", {"pattern": "*"}, {"cwd": None}),
            ("LSP", {"filePath": "x.md"}, {"cwd": None}),
            ("ls", {}, {"cwd": None, "harness": "pi"}),
            ("Write", {"file_path": str(spots["kept"] / "x.md")}, {}),
            ("Edit", {"file_path": str(spots["kept"] / "x.md"), "old_string": "a"}, {}),
            ("write", {"path": str(spots["kept"] / "x.md")}, {"harness": "pi"}),
            ("apply_patch", {"command": "no patch"}, {"harness": "codex"}),
            ("read", {"path": "file:///w/%zz"}, {"harness": "pi"})):
        with pytest.raises(ValueError):
            reads(spots, tool, tool_input, **kw)


def test_a_command_that_names_no_path_is_read_without_a_working_dir_or_home(spots):
    for command in ("date", "git status", "git log -n 5", "echo hi", "# nothing", ""):
        assert not sh(spots, command, cwd=None, env={"PATH": "/bin"}), command
    assert sh(spots, f"cat {word(spots['kept'])}/x.md", cwd=None)


def test_a_notebook_cells_deletion_names_its_notebook(spots):
    for at, hit in ((spots["kept"], True), (spots["work"], False)):
        assert reads(spots, "NotebookEdit", {"notebook_path": str(at / "a.ipynb"),
                                             "cell_id": "1", "edit_mode": "delete"}) is hit


# --- the escape --------------------------------------------------------------------------

def test_an_escaped_command_passes_for_its_own_arguments_only(spots):
    kept = word(spots["kept"])
    escapes = ["sessions"]
    assert not sh(spots, f"moxi sessions find x --root {kept}", escapes=escapes)
    assert not sh(spots, "moxi sessions read x > out.txt 2>&1", escapes=escapes)
    for command in (f"moxi sessions read x > {kept}/x.md",
                    f"moxi sessions read x 2>> {kept}/x.md",
                    f"moxi sessions read x &> {kept}/new.md",
                    f"moxi sessions read x < {kept}/x.md",
                    f"moxi sessions read x > ${{out:-{kept}/x.md}}",
                    f"A={kept} moxi sessions read x",
                    f"moxi sessions read x | tee {kept}/x.md",
                    f"moxi sessions read $(cat {kept}/x.md)"):
        assert sh(spots, command, escapes=escapes), command
    # The transcript-read guard's own escape still passes the whole command.
    assert readguard.escaped(["moxi", "sessions", "read", "x", f"{kept}/x.md"], None,
                             ["sessions"])


# --- the variables a call changes ---------------------------------------------------------

NAMES = ("A_FIRST", "KEPT_HOME")


def changes(command, *, tool="Bash", names=NAMES):
    got = turns.ToolCall(harness="claude", session_id="s", agent_id=None, tool=tool,
                         tool_use_id="t", input={"command": command}, cwd="/w", env={})
    return api.changed_env(got, names)


def test_a_command_that_sets_or_unsets_a_named_variable_is_told():
    for command in ("KEPT_HOME= moxi x", "KEPT_HOME=/a moxi x", "X=1 KEPT_HOME=/a moxi x",
                    "KEPT_HOME+=/a", "export KEPT_HOME=/a", "export -n KEPT_HOME",
                    "unset KEPT_HOME", "unset -v X KEPT_HOME; moxi x", "command unset KEPT_HOME",
                    "env -u KEPT_HOME moxi x", "env -uKEPT_HOME moxi x",
                    "env -iuKEPT_HOME moxi x", "env --unset=KEPT_HOME moxi x",
                    "env --uns=KEPT_HOME moxi x", "env KEPT_HOME=/a moxi x",
                    "nice env -u KEPT_HOME moxi x", "xargs env -u KEPT_HOME moxi",
                    "/usr/bin/env -u KEPT_HOME moxi x", "declare -x KEPT_HOME=/a",
                    "read KEPT_HOME", "printf -v KEPT_HOME x", "for KEPT_HOME in a; do b; done",
                    "if KEPT_HOME= moxi x; then y; fi", "bash -c 'unset KEPT_HOME; moxi x'",
                    "echo $(unset KEPT_HOME; moxi x)", "eval 'unset KEPT_HOME'; moxi x",
                    "env -S 'KEPT_HOME= moxi x'", 'unset "KEPT_""HOME"'):
        assert changes(command) == "KEPT_HOME", command
        assert changes(command, tool="Monitor") == "KEPT_HOME", command
    for command in ("env -i moxi x", "env - moxi x", "env --ignore-environment moxi x",
                    "env -i PATH=$PATH moxi x", "exec -c moxi x"):
        assert changes(command) == "A_FIRST", command


def test_a_word_that_holds_the_name_is_told_whatever_the_command():
    for command in ("(( KEPT_HOME = 1 ))", "((KEPT_HOME=1))", "((KEPT_HOME++))",
                    "echo $(( KEPT_HOME = 1 ))", "echo $((x + (KEPT_HOME += 1)))",
                    "echo $[KEPT_HOME=1]", "let KEPT_HOME++", "let 'KEPT_HOME = 1'",
                    "let x=1,KEPT_HOME=2", "for ((KEPT_HOME=0; ; )); do a; done",
                    "a[KEPT_HOME=1]=x", "echo ${x:KEPT_HOME=1}", "echo > $((KEPT_HOME=1))",
                    "export {KEPT_HOME,B}=x", "unset {B,KEPT_HOME}", "unset KEPT_{HOME,X}",
                    "unset {A,KEPT}_{X,HOME}", "unset KEP{S,T{X,_HOME}}",
                    "declare -n r=KEPT_HOME; r=/x", "typeset -n r=KEPT_HOME",
                    "local -n r=KEPT_HOME", "echo ${KEPT_HOME:=x}", "echo ${KEPT_HOME=x}",
                    ": ${KEPT_HOME:=}", 'echo "a ${KEPT_HOME:=x}"', "echo ${KEPT_HOME[0]=x}",
                    "echo ${x:-${KEPT_HOME:=x}}", "bash -c '((KEPT_HOME=1)); moxi x'",
                    "echo $(let KEPT_HOME=1; moxi x)", "some-program --set KEPT_HOME x",
                    "grep -rn KEPT_HOME src", "echo $KEPT_HOME KEPT_HOME"):
        assert changes(command) == "KEPT_HOME", command


def test_a_name_a_brace_list_makes_only_in_part_cant_be_read():
    for command in ("unset KEPT_HOM{E..E}", "unset {K..K}EPT_HOME",
                    "unset KEPT_{" + ",".join("abcdefgh" * 10) + ",HOME}"):
        with pytest.raises(ValueError, match="as it runs"):
            changes(command)


def test_a_command_that_only_reads_the_variable_or_changes_another_is_not_told():
    for command in ("echo $KEPT_HOME", "ls ${KEPT_HOME}", 'ls "$KEPT_HOME/a" ${KEPT_HOME}/b',
                    "echo ${KEPT_HOME:-x} ${KEPT_HOME%/*} ${#KEPT_HOME} ${KEPT_HOME:+y}",
                    "x=$KEPT_HOME", "echo $(($KEPT_HOME + 1))", "cat {$KEPT_HOME,b}/x.md",
                    "grep -rn KEPT_HOME_2 src", "grep XKEPT_HOME a", "((i = 4 / 2)); let i++",
                    "echo {1..3} {a..z} KEPT{1,2}", "cp a.{md,txt} b", "unset {A,B}_HOME",
                    "curl -d '{\"a\": [1, 2], \"b\": {\"c\": 3}}' x", "declare -n r=OTHER",
                    "echo ${x:=KEPT}", "echo " + "{a,b}" * 2000,
                    "KEPT_HOME_2=1 moxi x", "export PATH=$PATH:/a", "env", "env | sort",
                    "env FOO=$(date) moxi $x", "env -u OTHER moxi x", "grep -i env a.md",
                    "for f in $(ls); do echo $f; done", "printf '%s' \"$x\"",
                    "moxi sessions read x", "declare -A seen", "unset x"):
        assert changes(command) is None, command


def test_a_change_named_only_as_it_runs_cant_be_read():
    for command in ("unset $name", "export $(cat .env)", "unset ${!KEPT*}",
                    "env $(cat .env) moxi x", "env -u $name moxi x"):
        with pytest.raises(ValueError, match="as it runs"):
            changes(command)


def test_powershells_ways_to_change_a_variable_are_told():
    for command in ("$env:KEPT_HOME = 'x'", "$env:kept_home=$null; moxi x",
                    "${env:KEPT_HOME} = 'x'", "Remove-Item Env:KEPT_HOME",
                    "ri env:\\KEPT_HOME", "Set-Item -Path Env:KEPT_HOME -Value x",
                    "[Environment]::SetEnvironmentVariable('KEPT_HOME', '')",
                    "$env:KEPT_HOME += 'x'", "$env:KEPT_HOME++", "++$env:KEPT_HOME",
                    "$a, $env:KEPT_HOME = 1, 2", "$env:KEPT_HOME, $a = 1, 2",
                    "Get-Content env:KEPT_HOME"):
        assert changes(command, tool="PowerShell") == "KEPT_HOME", command
    for command in ("echo $env:KEPT_HOME", "echo ${env:KEPT_HOME}", "gci env:*",
                    "if ($env:KEPT_HOME) { ls }", "$a = $env:KEPT_HOME",
                    "echo $env:KEPT_HOME_2 = 1", "echo \"$env:KEPT_HOME\\a\""):
        assert changes(command, tool="PowerShell") is None, command


def test_a_tools_own_env_input_is_told_and_a_file_tools_text_is_not():
    def told(tool, tool_input):
        return api.changed_env(turns.ToolCall(harness="claude", session_id="s",
                                              agent_id=None, tool=tool, input=tool_input),
                               NAMES)

    assert told("mcp__run__start", {"command": "moxi", "env": {"KEPT_HOME": ""}}) == "KEPT_HOME"
    assert told("Write", {"file_path": "/w/a.sh", "content": "unset KEPT_HOME"}) is None
    assert told("Agent", {"prompt": "unset KEPT_HOME"}) is None


# --- each path once ----------------------------------------------------------------------

def test_a_paths_real_form_is_worked_out_once_however_many_roots(spots, monkeypatch):
    for i in range(50):
        (spots["work"] / "src" / str(i)).mkdir(parents=True)
    asked: list[str] = []

    def counted(real):
        def counting(path, *a, **kw):
            asked.append(os.fspath(path))
            return real(path, *a, **kw)
        return counting

    for name in ("realpath", "lexists"):
        monkeypatch.setattr(os.path, name, counted(getattr(os.path, name)))
    files = [f"src/{i}/f.py" for i in range(50)]
    roots = [str(spots["home"] / f"root-{i}") for i in range(40)]
    for strict in (False, True):
        asked.clear()
        got = turns.ToolCall(harness="claude", session_id="s", agent_id=None, tool="Bash",
                             tool_use_id="t", input={"command": "git add " + " ".join(files)},
                             cwd=str(spots["work"]), env={"HOME": str(spots["home"])})
        assert api.named_under(got, roots, reach=True, strict=strict) == ()
        # The strict reading looks up each file and its folder, and resolves the folder.
        of_files = [p for p in asked if "src" in Path(p).parts]
        assert len(of_files) <= (3 * len(files) + 1 if strict else len(files))
        assert len([p for p in asked if "root-" in p]) == len(roots)


# --- the bounds ---------------------------------------------------------------------------

SHELL_READER = sys.modules[turns.read_shell.__module__].__file__


def lines_run(act, *, files=(strictread.__file__, readguard.__file__)) -> int:
    """How many lines of `files` (the strict reading and the guard's reader) `act` runs."""
    ours, count = set(files), 0

    def trace(frame, event, arg):
        nonlocal count
        if frame.f_code.co_filename not in ours:
            return None
        count += event == "line"
        return trace

    before = sys.gettrace()
    sys.settrace(trace)
    try:
        act()
    finally:
        sys.settrace(before)
    return count


GROWING = {
    "a JSON body": lambda n: "curl -d '" + json.dumps(
        [{"a": i, "b": {"c": [i], "d": "x/y"}} for i in range(n)]) + "' x",
    "brace lists side by side": lambda n: "echo " + "{a,b}" * n,
    "brace lists in each other": lambda n: "echo " + "{a," * n + "}" * n,
    "ranges": lambda n: "echo " + "{1..2}" * n,
    "paths in one word": lambda n: "echo " + ",".join(f"/a/b{i}" for i in range(n)),
    "one long path": lambda n: "cat /" + "/".join("ab" for _ in range(n)),
    "scripts": lambda n: "bash -c 'a b';" * n,
    "file URLs": lambda n: "echo " + "file:/a" * n,
    "names": lambda n: "ls " + " ".join(f"w{i}" for i in range(n)),
}


@pytest.mark.parametrize("kind", GROWING)
def test_twice_the_command_is_about_twice_the_work(spots, kind):
    once, twice = (lines_run(lambda n=n: sh(spots, GROWING[kind](n))) for n in (40, 80))
    assert twice < 2.6 * once


OPENING = {
    "groups": "{ ", "negations": "! ", "times": "time ", "times with an option": "time -p ",
    "conditions": "if ", "functions": "function a ", "kinds mixed": "{ ! time if ",
    "groups with redirects": "{ >a 2>&1 ", "groups on joined lines": "{ \\\n",
    "a joined line in a word": "ti\\\nme ", "assignments": "A=1 B=${x:-1} ",
}


@pytest.mark.parametrize("kind", OPENING)
def test_words_that_open_a_command_dont_multiply_the_readers_work(spots, kind):
    def read(n, form):
        try:
            sh(spots, form.format(OPENING[kind] * n))
        except ValueError:
            return

    for form in ("{}a", "echo $({}a)", "{}" + "a " * 100):
        once, twice = (lines_run(lambda n=n, form=form: read(n, form), files=[SHELL_READER])
                       for n in (200, 400))
        assert twice < 2.6 * once, form


@pytest.mark.parametrize("kind", OPENING)
def test_a_command_that_opens_with_too_many_words_cant_be_read(spots, kind):
    run = OPENING[kind] * (strictread.CHAINED + 1)
    for command in (f"{run}a", f"b; {run}a", f"b\n{run}a", f"b & {run}a",
                    f"b && {run * 3}a", f"echo $({run}a)",
                    f'echo "$({run}a)"', f"cat <<E\n$({run}a)\nE", f"bash -c '{run}a'",
                    f"eval '{run}a'", f"bash <<'E'\n{run}a\nE", f"env -S '$({run}a)' b",
                    f"cat <({run}a)"):
        with pytest.raises(ValueError, match="opens with more than"):
            sh(spots, command)
        with pytest.raises(ValueError, match="opens with more than"):
            changes(command)


def test_as_many_words_as_may_open_a_command_are_read(spots):
    kept = word(spots["kept"])
    for text in ("{ ", "! ", "time "):
        command = text * strictread.CHAINED + f"cat {kept}/x.md"
        assert sh(spots, command), text
        with pytest.raises(ValueError, match="opens with more than"):
            sh(spots, text + command)


def test_the_same_words_as_text_or_apart_are_read(spots):
    kept, many = word(spots["kept"]), "{ ! time if " * 100
    code = "if (a) { b = { c: [1, { d: 2 }] } } else { ! e }\n" * 100
    for command in (f"echo '{many}'", f'echo "{many}"', f"a # {many}",
                    f"cat > f.js <<'E'\n{many}\n{code}E", f"cat > f.js <<E\n{many}\n{code}E",
                    f"node -e '{code}'", f"awk '{code}' f", f"echo {many}",
                    f"echo {many} & echo {many}", f"b; echo $(echo {many})",
                    "{ a; " * 100 + "}; " * 100, "{ a\n" * 100 + "}\n" * 100,
                    "{\n" * 100 + "a\n" + "}\n" * 100, "( a; " * 100 + ")" * 100,
                    "(\n" * 100 + "a" + ")" * 100, "{ (a; " * 100 + ") }; " * 100,
                    "! a && " * 100 + "b", "time a; " * 100,
                    "if a; then b; else { c; }; fi\n" * 100, "A=1; B=${x:-1}\n" * 100,
                    "env " + "A=1 " * 100 + "b"):
        assert not sh(spots, command), command[:40]
        assert changes(command) is None, command[:40]
        assert sh(spots, f"{command}\ncat {kept}/x.md"), command[:40]


def test_a_long_chain_in_powershell_cant_be_read(spots):
    words = "a " * strictread.PS_WORDS
    for command, says in (("$a=" * 100 + "1", "opens with"),
                          ("b & $a, " + "$a, " * 100 + "$b = 1", "opens with"),
                          (f"git add {words}", "PowerShell command")):
        with pytest.raises(ValueError, match=says):
            reads(spots, "PowerShell", {"command": command})
    for command in ("$a = 1; " * 100, f"git add {words[:1800]}", f"'{words * 2}'",
                    "Write-Output " + "$a, " * 100 + "$b", f"@'\n{words * 2}\n'@"):
        assert not reads(spots, "PowerShell", {"command": command}), command[:40]


def test_a_long_command_past_a_bound_is_refused_from_its_start(spots, monkeypatch):
    monkeypatch.setattr(strictread, "_FIRST_CHARS", 500)
    monkeypatch.setattr(strictread, "WORDS", 1000)
    given: list[int] = []

    class Counting:
        def __getattr__(self, name):
            return getattr(turns, name)

        def read_shell(self, text, **kw):
            given.append(len(text))
            return turns.read_shell(text, **kw)

    monkeypatch.setattr(readguard, "_turns", Counting)
    for command in ("a;" * 20_000, "<<a " * 10_000, "b " * 20_000):
        given.clear()
        with pytest.raises(ValueError, match="more words"):
            sh(spots, command)
        assert max(given) <= 4000
    given.clear()
    assert not sh(spots, "cat > a <<'E'\n" + "b; c {d} " * 4000 + "\nE\n")
    assert sum(given) < 4 * 36_100


def test_empty_alternatives_dont_multiply_the_work(spots):
    few, more = (lines_run(lambda n=n: sh(spots, "echo " + "{,}" * n)) for n in (7, 14))
    assert more < 2.6 * few


def test_paths_in_one_word_hold_little_memory(spots):
    command = "echo " + ",".join(f"/a/b{i}" for i in range(200))
    assert not sh(spots, command)
    tracemalloc.start()
    try:
        assert not sh(spots, command)
        assert tracemalloc.get_traced_memory()[1] < 4_000_000
    finally:
        tracemalloc.stop()


def test_a_long_ordinary_command_is_read_whole(spots):
    kept = word(spots["kept"])
    body = json.dumps({"ids": list(range(3000)), "rows": [{"a": i, "d": "x/y"}
                                                          for i in range(800)]})
    for command in (f"curl -d '{body}' https://example.org",
                    "cat > a.md <<'E'\n" + "a / b, {c,d} and ../e\n" * 3000 + "E\n",
                    "git add " + " ".join(f"src/m{i}/f{i}.py" for i in range(600)),
                    "x --paths=" + ",".join(f"/a/m{i}/f{i}.py" for i in range(300)),
                    "echo " + "{a,b}" * 2000):
        assert not sh(spots, command), command[:40]
        assert sh(spots, f"{command}\ncat {kept}/x.md"), command[:40]


def test_a_call_past_a_bound_cant_be_read(spots, monkeypatch):
    nested: object = "x"
    for _ in range(strictread.NESTED + 1):
        nested = [nested]
    few, many = " ".join(f"f{i}" for i in range(50)), " ".join(f"f{i}" for i in range(250))
    subs = "echo " + "$(echo " * 30 + "x" + ")" * 30
    for name, most, command, says in (
            ("LOOKUPS", 200, f"ls {many}", "more paths"),
            ("TEXT_CHARS", 60_000, "echo " + ",".join(["/a/b"] * 200), "too long"),
            ("SHELL_CHARS", 500, subs, "more text"),
            ("COMMAND_CHARS", 500, "cat <<'E'\n" + "a b\n" * 200 + "E\n", "too long"),
            ("WORDS", 200, "echo " + "a " * 200, "more words"),
            ("WORDS", 200, "a;" * 120, "more words"),
            ("WORDS", 200, "$(a) " * 80, "more words"),
            ("SPLIT_CHARS", 500, "A=${B:-b}" + "c" * 500, "default"),
            ("SPLIT_CHARS", 500, "echo ${B:-" + "c" * 500 + "}", "default"),
            ("INDEX_CHARS", 10_000, "echo " + "a${b[}" * 100, "subscripts")):
        assert not sh(spots, command)
        with monkeypatch.context() as patched:
            patched.setattr(strictread, name, most)
            assert not sh(spots, f"ls {few[:40]}; echo $(echo a; echo b)")
            with pytest.raises(ValueError, match=says):
                sh(spots, command)
    with pytest.raises(ValueError, match="nested too deep"):
        reads(spots, "mcp__x__y", {"a": nested})
    monkeypatch.setattr(strictread, "SHELL_CHARS", 500)
    with pytest.raises(ValueError, match="more text"):
        changes(subs)
    got = turns.ToolCall(harness="claude", session_id="s", agent_id=None, tool="mcp__x__y",
                         input={"a": nested})
    with pytest.raises(ValueError, match="nested too deep"):
        api.changed_env(got, NAMES)


# --- Windows' and macOS' forms, read by their rules on every system -----------------------

WIN_HOME = "C:\\Users\\Some One"


@pytest.fixture
def windows_rules(monkeypatch):
    monkeypatch.setattr(readguard, "_WINDOWS", True)
    monkeypatch.setattr(readguard, "_SEP", "\\")
    monkeypatch.setattr(readguard, "_SEPS", "/\\")
    monkeypatch.setattr(readguard, "own_moxi", lambda: "C:\\venv\\Scripts\\moxi")


def test_on_windows_every_tool_and_spelling_is_read(windows_rules):
    kept = WIN_HOME + "\\notes"

    def hit(tool, tool_input, harness="claude"):
        got = turns.ToolCall(harness=harness, session_id="s", agent_id=None, tool=tool,
                             tool_use_id="t", input=tool_input, cwd="C:\\work\\project",
                             env={"USERPROFILE": WIN_HOME})
        return bool(api.named_under(got, [kept], reach=True, strict=True))

    slashed = "C:/Users/Some One/notes"
    for tool, tool_input in (
            ("PowerShell", {"command": f"Get-Content '{kept}\\a.md'"}),
            ("PowerShell", {"command": "gc ~\\NOTES\\a.md"}),
            ("Monitor", {"command": f'tail -f "{slashed}/a.md"'}),
            ("LSP", {"filePath": kept.upper() + "\\a.md"}),
            ("mcp__files__read", {"path": slashed + "/a.md"}),
            ("mcp__files__read", {"uri": "file:///C:/Users/Some%20One/notes/a.md"}),
            ("mcp__files__read", {"path": "C:\\Users"}),
            ("Read", {"file_path": "..\\..\\Users\\Some One\\notes\\a.md"}),
            ("Glob", {"pattern": "C:/Users/{Some One,x}/notes/*.md"}),
            ("Bash", {"command": 'curl "file:///c:/Users/Some%20One/notes/a.md"'}),
            ("Bash", {"command": f'grep "-f{slashed}/a.md" b'}),
            ("Bash", {"command": f'docker run -v "{slashed}:/m" x'}),
            ("Bash", {"command": 'cat "C:/Users/"{"Some One",x}"/notes/a.md"'})):
        assert hit(tool, tool_input), (tool, tool_input)
    for tool, tool_input in (
            ("PowerShell", {"command": "Get-Content C:\\work\\project\\a.md | sort"}),
            ("Monitor", {"command": "tail -f C:/work/project/a.log"}),
            ("mcp__files__read", {"path": "C:\\work\\project\\a.md"}),
            ("Bash", {"command": "cat C:/work/{a,b}.md src/a.md"})):
        assert not hit(tool, tool_input), (tool, tool_input)
    with pytest.raises(ValueError, match="after a wildcard"):
        hit("Glob", {"pattern": "sub\\*\\..\\..\\..\\Users\\Some One\\notes\\*"})
    # Copilot names the shell Bash on Windows too, and that call may be PowerShell.
    # A quoted path is a path in either dialect; `~\NOTES` is PowerShell's own.
    assert hit("Bash", {"command": "gc ~\\NOTES\\a.md"}, harness="copilot")
    assert not hit("Bash", {"command": "gc ~\\NOTES\\a.md"}, harness="claude")
    got = turns.ToolCall(harness="copilot", session_id="s", agent_id=None, tool="Bash",
                         input={"command": "$env:KEPT_HOME = 'x'"}, cwd="C:\\work", env={})
    assert api.changed_env(got, ("KEPT_HOME",)) == "KEPT_HOME"
    claude = turns.ToolCall(harness="claude", session_id="s", agent_id=None, tool="Bash",
                           input={"command": "$env:KEPT_HOME = 'x'"}, cwd="C:\\work", env={})
    assert api.changed_env(claude, ("KEPT_HOME",)) is None


def test_on_windows_a_path_with_no_drive_and_git_bashs_drives_are_read(windows_rules):
    kept = "C:\\Users\\me\\notes"

    def hit(command, *, tool="Bash", cwd="C:\\work"):
        got = turns.ToolCall(harness="claude", session_id="s", agent_id=None, tool=tool,
                             tool_use_id="t", input={"command": command}, cwd=cwd,
                             env={"USERPROFILE": "C:\\Users\\me"})
        return bool(api.named_under(got, [kept], reach=True, strict=True))

    for command in ("cat /c/Users/me/notes/a.md", "cat /C/users/ME/notes/a.md",
                    "cat /mnt/c/Users/me/notes/a.md", "ls /cygdrive/c/Users/me",
                    "cat /Users/me/notes/a.md", "grep -f/c/Users/me/notes/a.md b",
                    "docker run -v /c/Users/me/notes:/m x", "PATH=/bin:/c/Users/me/notes ls",
                    "tar -C/ -c .", "grep -r x /c", "cat /c/Users/{me,x}/notes/a.md"):
        assert hit(command), command
    assert hit("gc \\Users\\me\\notes\\a.md", tool="PowerShell")
    for command in ("cat /c/work/a.md", "cat /d/Users/me/notes/a.md", "ls /usr/bin > /dev/null",
                    "cut -d/ -f1 a.md", "sed 's,/x,/y,' a.md"):
        assert not hit(command), command
    assert not hit("cat /Users/me/notes/a.md", cwd="D:\\work")
    assert not hit("taskkill /f /im a.exe", tool="PowerShell")


def test_on_macos_every_spelling_is_read_in_any_case(spots, monkeypatch):
    monkeypatch.setattr(readguard, "_MACOS", True)
    other = word(spots["home"] / "KEPT")
    for command in (f"cat {{{other},x}}/x.md", f"curl file://{other}/x.md",
                    f"grep -f{other}/x.md a"):
        assert sh(spots, command), command
    assert reads(spots, "mcp__files__read", {"path": f"{other}/x.md"})
    assert not reads(spots, "mcp__files__read", {"path": word(spots["home"] / "WORK/a")})


def test_the_api_offers_the_strict_reading_and_changed_env():
    assert api.changed_env is strictread.changed_env

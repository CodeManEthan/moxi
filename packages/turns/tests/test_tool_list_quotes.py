"""Tool lists: quoted text in an admitted shell command, and refusals that name each cause
the call hit with the form that would pass."""

from __future__ import annotations

import pytest

from moxi_turns import tool_list as tl
from moxi_turns.guards import Deny, ToolCall

#: A main agent's list that asks its subconscious through a listed command.
MAIN = ["read", "search", "command:moxi memory search", "command:moxi sessions read",
        "command:moxi launcher child subcon"]
FORMS = "read (cat, head, tail, wc, cut); search (grep, ls); moxi memory search; " \
    "moxi sessions read; moxi launcher child subcon"

BACKGROUND = "run it in the foreground: leave out run_in_background"
TIMEOUT = "leave out timeout: a listed command runs under the harness's own"
CHARACTERS = ("text holding ; & < > ( ) { } $ ` \\ ! goes inside quotes: single quotes, "
              "or double quotes with each backslash, dollar sign, backtick and double "
              "quote backslash-escaped")
UNCLOSED = "close each quote"
UNPRINTABLE = "write the command on one line, with no tab or control character"
FORM = "use only a lone '|' between commands, with no comment and no assignment"
NOT_TEXT = "the command must be text"
CAUSES = (BACKGROUND, TIMEOUT, CHARACTERS, UNCLOSED, UNPRINTABLE, FORM, NOT_TEXT)
#: The whole rule, which a refusal with no cause it can name gives.
RULE = ("plain pipelines only: start each command with the bare words shown, not an "
        "executable path; use only '|' between commands, never ';', with no redirection, "
        "substitution, comment, or background operator")


def unadmitted(*words: str) -> str:
    verb = "is not an admitted command" if len(words) == 1 else "are not admitted commands"
    return (f"{', '.join(words)} {verb}; start each command with the bare words shown, "
            "not an executable path")


def refusal(*causes: str, forms: str = FORMS) -> str:
    return ("not in this session's tool list: Bash; " + "; ".join(causes)
            + f"; admitted shell forms: {forms}")


def call(tool_input, *, tool="Bash", entries=MAIN, refuse=None):
    env = {tl.TOOLS_ENV: tl.stamp(entries, None)}
    if refuse is not None:
        env[tl.REFUSE_ENV] = tl.refuse_stamp(refuse)
    return ToolCall(harness="claude", session_id="s1", agent_id=None, tool=tool,
                    input=tool_input, cwd=None, env=env)


def denied(tool_input, **kwargs) -> str | None:
    answer = tl.judge(call(tool_input, **kwargs))
    return answer.reason if isinstance(answer, Deny) else None


# -- asks a main agent sent its subconscious ----------------------------------------------

ASKS = [
    'moxi launcher child subcon "Total amount the user spent on luxury items in the past '
    'few months (as of 2023-05-30): every luxury purchase mentioned (e.g. designer '
    'handbags, watches, jewelry, shoes, clothing), with item, price, and date, and the '
    'sum"',
    'moxi launcher child subcon "User\'s past meal prep, cooking, recipes they\'ve tried '
    'or liked, dietary preferences/restrictions, kitchen equipment, favorite cuisines — '
    'to suggest new meal prep recipes for next week (today 2023-05-30)"',
    'moxi launcher child subcon "Which event did the user participate in first: the '
    'charity gala or the charity bake sale? Find dates of each (today is 2023/05/01)."',
    'moxi launcher child subcon "What new kitchen gadget did the user invest in before '
    'getting the Air Fryer? Look for mentions of air fryer purchase and any earlier '
    'kitchen gadget purchases (e.g., Instant Pot, slow cooker, stand mixer) with dates."',
]


@pytest.mark.parametrize("command", ASKS)
def test_an_ask_with_parentheses_inside_its_quotes_is_admitted(command):
    assert denied({"command": command}) is None


GATHERING = ('moxi launcher child subcon "Which event did the user participate in first: '
             'the charity gala or the charity bake sale? Find dates of each (today is '
             '2023/05/01)."')
GATHERING_AGAIN = ('moxi launcher child subcon "charity gala vs charity bake sale: which '
                   'did the user attend first, with dates"')
IPAD = ('moxi launcher child subcon "When did the user buy their iPad case and when did '
        'it arrive? Need purchase date and arrival date to compute days between."')


@pytest.mark.parametrize("tool_input, cause", [
    ({"command": GATHERING, "timeout": 30000}, TIMEOUT),
    ({"command": GATHERING_AGAIN, "timeout": 30000}, TIMEOUT),
    ({"command": IPAD, "run_in_background": True}, BACKGROUND),
])
def test_a_call_refused_for_a_field_names_that_field_alone(tool_input, cause):
    assert denied(tool_input) == refusal(cause)


def test_the_call_without_its_field_is_admitted():
    assert denied({"command": IPAD}) is None
    assert denied({"command": GATHERING}) is None


def test_one_refusal_names_every_cause_in_order():
    reason = denied({"command": "cat a; rm b", "run_in_background": True,
                     "timeout": 5000})
    assert reason == refusal(BACKGROUND, TIMEOUT, CHARACTERS, unadmitted("rm"))


def test_a_report_refusal_is_headed_by_the_field_it_hit():
    entries = [*MAIN, "command:moxi turns report"]
    reason = denied({"command": "moxi turns report 'Found: one'", "timeout": 5000},
                    entries=entries)
    assert reason == f"{TIMEOUT}; {tl.REPORT_REFUSAL}"
    reason = denied({"command": "moxi turns report 'Found: one'", "timeout": 5000,
                     "run_in_background": True}, entries=entries)
    assert reason == f"{BACKGROUND}; {TIMEOUT}; {tl.REPORT_REFUSAL}"
    assert denied({"command": "moxi turns report 'Found: one'"}, entries=entries) is None


# -- the quoting rule --------------------------------------------------------------------

@pytest.mark.parametrize("char", sorted(tl.REFUSED_CHARS))
def test_each_refused_character_inside_single_quotes_is_admitted(char):
    assert denied({"command": f"moxi memory search 'a {char} b'"}) is None
    assert denied({"command": f"moxi memory search 'a{char}b'"}) is None


@pytest.mark.parametrize("char", list(";&<>(){}!"))
def test_each_inert_character_inside_double_quotes_is_admitted(char):
    assert denied({"command": f'moxi memory search "a {char} b"'}) is None


@pytest.mark.parametrize("escaped", ["\\$", "\\`", "\\\\", '\\"'])
def test_an_escaped_active_character_inside_double_quotes_is_admitted(escaped):
    assert denied({"command": f'moxi memory search "a {escaped} b"'}) is None


@pytest.mark.parametrize("command", [
    'moxi memory search "a $HOME b"',
    'moxi memory search "a `id` b"',
    'moxi memory search "a \\z"',
    'moxi memory search "$(id)"',
])
def test_an_unescaped_active_character_inside_double_quotes_is_refused(command):
    assert denied({"command": command}) == refusal(CHARACTERS)


@pytest.mark.parametrize("char", sorted(tl.REFUSED_CHARS))
def test_each_refused_character_outside_quotes_is_refused(char):
    reason = denied({"command": f"moxi memory search a{char}b"})
    assert reason is not None and CHARACTERS in reason


def test_an_apostrophe_inside_double_quotes_is_admitted():
    assert denied({"command": 'moxi memory search "the child\'s result"'}) is None


@pytest.mark.parametrize("command, cause", [
    ("moxi memory search 'unclosed", UNCLOSED),
    ('moxi memory search "unclosed', UNCLOSED),
    ("moxi memory search 'a\tb'", UNPRINTABLE),
    ('moxi memory search "a\nb"', UNPRINTABLE),
])
def test_an_unclosed_quote_or_an_unprintable_character_is_refused(command, cause):
    assert denied({"command": command}) == refusal(cause)


def test_quotes_join_with_bare_text_into_one_word_matched_word_for_word():
    assert denied({"command": 'moxi memory search a"(b)"c\'{d}\''}) is None
    assert tl.plain_pipeline('moxi memory search a"(b)"c') == \
        [["moxi", "memory", "search", "a(b)c"]]
    assert denied({"command": '"moxi" memory search x'}) is None
    assert denied({"command": "moxi 'memory search' x"}) == refusal(unadmitted("moxi"))


def test_a_quoted_operator_is_text_and_a_bare_one_is_still_read():
    assert denied({"command": "moxi memory search 'a || b # c'"}) is None
    assert denied({"command": "moxi memory search 'x' || cat a"}) == refusal(FORM)
    assert denied({"command": "moxi memory search 'x' | grep -c y"}) is None


# -- every refusal names a cause ---------------------------------------------------------

@pytest.mark.parametrize("command, causes", [
    ("rm -rf x", [unadmitted("rm")]),
    ("cat a > b", [CHARACTERS]),
    ("cat a; rm b", [CHARACTERS, unadmitted("rm")]),
    ("cat a && ls", [CHARACTERS]),
    ("cat a || ls", [FORM]),
    ("cat $(ls)", [CHARACTERS]),
    ("cat `ls`", [CHARACTERS]),
    ("ls &", [CHARACTERS]),
    ("cat a | python3", [unadmitted("python3")]),
    ("moxi memory forget x", [unadmitted("moxi")]),
    ("moxi memory", [unadmitted("moxi")]),
    ("X=1 cat a", [FORM]),
    ("X=1 rm a", [FORM, unadmitted("rm")]),
    ("cat a # c", [FORM]),
    ("cat 'unclosed", [UNCLOSED]),
    ("cat a |", [FORM]),
    ("| cat a", [FORM]),
    ("echo hi", [unadmitted("echo")]),
    ("echo hi | rm x | echo y", [unadmitted("echo", "rm")]),
    ("cat\ta\x07", [UNPRINTABLE]),
    ("cat a; rm 'b", [CHARACTERS, UNCLOSED, unadmitted("rm")]),
    ("{ cat a; }", [CHARACTERS]),
    ("! cat a", [CHARACTERS]),
    ("/usr/bin/cat a", [unadmitted("/usr/bin/cat")]),
    ("", [FORM]),
    ("   ", [FORM]),
])
def test_each_refused_command_names_its_causes(command, causes):
    assert denied({"command": command}) == refusal(*causes)


REFUSED = [
    "rm -rf x", "cat a > b", "cat a; rm b", "cat a && ls", "cat a || ls", "cat $(ls)",
    "cat `ls`", "ls &", "cat a | python3", "moxi memory forget x", "moxi memory",
    "X=1 cat a", "cat a # c", "cat 'unclosed", "cat a |", "echo hi", "cat\ta\x07", "",
    "cat a 2>b", "cat a |& b", "cat <<EOF", "cat a\nrm b", "cat ~root/$x", "cat {a,b}",
    'cat "a', "cat 'a' \"b", "(cat a)", "cat a\\ b", "cat $'a'", "cat $((1+1))", "a=b",
    "cat a | | cat b", "cat a ||", "cat >", "moxi memory search \"a\" $x",
    *[f"cat a{char}b" for char in sorted(tl.REFUSED_CHARS)],
]


@pytest.mark.parametrize("command", REFUSED)
def test_every_refused_shell_call_names_at_least_one_cause(command):
    reason = denied({"command": command})
    assert reason is not None and RULE not in reason
    named = reason.removeprefix("not in this session's tool list: Bash; ")
    assert any(cause in named for cause in CAUSES) or "admitted command" in named


@pytest.mark.parametrize("tool_input", [
    {"command": ["ls"]}, {"command": None}, {}, {"command": 3},
])
def test_a_command_that_is_not_text_names_that(tool_input):
    assert denied(tool_input) == refusal(NOT_TEXT)
    assert denied({**tool_input, "timeout": 1}) == refusal(TIMEOUT, NOT_TEXT)


def test_a_refusal_with_no_cause_it_can_name_gives_the_whole_rule(monkeypatch):
    monkeypatch.setattr(tl, "_shell_causes", lambda tool_input, entries: [])
    assert denied({"command": "rm x"}) == \
        f"not in this session's tool list: Bash; admitted shell forms ({RULE}): {FORMS}"


# -- held as before ----------------------------------------------------------------------

def test_quoting_a_refused_command_keeps_it_refused():
    refuse = [("subcon", ["command:moxi memory search"])]
    for command in ('"moxi" memory search x', "'moxi' 'memory' search x",
                    "mo''xi memory search x",
                    'moxi launcher child subcon "$(moxi memory search x)"'):
        reason = denied({"command": command}, refuse=refuse)
        assert reason is not None, command
        assert reason.startswith("command:moxi memory search is refused while child "
                                 "subcon is on"), command


def test_quoted_text_that_only_names_a_refused_command_is_an_argument():
    refuse = [("subcon", ["command:moxi memory search"])]
    command = 'moxi launcher child subcon "what did moxi memory search find"'
    assert denied({"command": command}, refuse=refuse) is None


def test_a_powershell_call_stays_outside_every_list():
    assert denied({"command": "moxi memory search 'x'"}, tool="PowerShell") == \
        "not in this session's tool list: PowerShell"

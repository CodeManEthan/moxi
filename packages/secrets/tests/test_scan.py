"""The scan: the dated misses, the probe misses, no-hit cases, gitleaks' behaviour,
scan_lines and the import's weight."""

from __future__ import annotations

import importlib
import subprocess
import sys

import corpus
import pytest
from conftest import HAS_RE2

from moxi_secrets import SETS, Hit, describe, redact, scan, scan_lines
from moxi_secrets import engine as eng_mod
scan_mod = importlib.import_module("moxi_secrets.scan")

GITLEAKS = ("credentials", "broad")


def rules_of(hits):
    return {(h.set, h.rule) for h in hits}


# -- the dated misses and the probe misses ------------------------------------------------

def test_the_dated_misses_hit_in_their_sets(engine_name):
    r = corpus.rng(1)
    cases = [
        ("bare " + corpus.discord(r) + " end", "credentials", "discord-bot-token"),
        ("GET https://api.telegram.org/bot" + corpus.telegram(r) + "/getMe",
         "credentials", "telegram-bot-token"),
        ("dsn " + corpus.url_credential(r), "credentials", "url-credential"),
        ("dsn " + corpus.url_credential(r, "admin"), "credentials", "url-credential"),
        (corpus.password_assignment(r), "broad", "credential-assignment"),
    ]
    for text, set_name, rule in cases:
        assert (set_name, rule) in rules_of(scan(text, GITLEAKS)), rule


def test_the_probe_misses_hit_and_its_false_positives_stay_quiet(engine_name):
    r = corpus.rng(2)
    for make, rule in [(corpus.stripe, "stripe-access-token"),
                       (corpus.google_api, "gcp-api-key"),
                       (lambda r: corpus.github(r, "o"), "github-oauth"),
                       (lambda r: corpus.github(r, "s"), "github-app-token"),
                       (corpus.jwt, "jwt"), (corpus.bws, "bws-access-token"),
                       (corpus.google_refresh, "google-oauth-refresh-token"),
                       (corpus.google_access, "google-oauth-access-token"),
                       (corpus.google_client_secret, "google-oauth-client-secret")]:
        value = make(r)
        text = f"value: {value}\n"
        hits = [h for h in scan(text, ("credentials",)) if h.rule == rule]
        assert hits, rule
        assert any(text[h.start:h.end] in value for h in hits)
    iban = corpus.iban(r)
    assert rules_of(scan(f"pay to {iban} today", ("personal-data",))) == {
        ("personal-data", "iban")}
    quiet = "id 123456789, ssn 000-12-3456, number " + corpus.card(r, 16, "9")
    assert scan(quiet, ("personal-data",)) == []


def test_the_local_header_rules_hit_in_each_form(engine_name):
    r = corpus.rng(4)
    for form in ('curl -H "{h}: {s} {t}" https://api.example.test',
                 "GET /v1 HTTP/1.1\r\n{h}: {s} {t}\r\n",
                 '{{"{h}": "{s} {t}"}}'):
        token = corpus.chars(r, 40, corpus.ALNUM + "._-")
        text = form.format(h="Author" + "ization", s="Bearer", t=token)
        hits = [h for h in scan(text, ("credentials",)) if h.rule == "authorization-bearer"]
        assert [text[h.start:h.end] for h in hits] == [token], form
    for kind, tail in (("RSA", ""), ("OPENSSH", ""), ("PGP", " BLOCK")):
        header = corpus.key_header(kind, tail)
        hits = scan(f"key:\n{header}\n", ("credentials",))
        assert [(h.rule, h.start, h.end) for h in hits] == [
            ("private-key-header", 5, 5 + len(header))], kind


# -- the slash run ---------------------------------------------------------------------------

def slash_secret(r, size=40, *, floor=4.5):
    """A random base64 run of `size` that holds a `/`, every case and a digit, no `//`,
    and entropy above `floor`."""
    while True:
        value = corpus.chars(r, size, corpus.ALNUM + "+/")
        if ("/" in value and "//" not in value and any(c.isupper() for c in value)
                and any(c.islower() for c in value) and any(c.isdigit() for c in value)
                and scan_mod._entropy(value) > floor):
            return value


def test_a_bare_random_run_holding_a_slash_hits_in_broad(engine_name):
    r = corpus.rng(11)
    for _ in range(20):
        value = slash_secret(r)
        for text in (value, f"export {value}\n", f'"{value}"', f"key ({value}==) ok"):
            hits = [h for h in scan(text, ("broad",)) if h.rule == "high-entropy-slash-run"]
            assert hits and value in text[hits[0].start:hits[0].end], text
            assert "high-entropy-slash-run" in redact(text, ("broad",))


def test_the_slash_run_misses_few_random_runs_by_its_floor(engine_name):
    # A random 40-character base64 run falls at or under the 4.5 floor about 2% of the
    # time; its shape holds nothing else that would keep it whole.
    r = corpus.rng(13)
    values = [slash_secret(r, floor=0.0) for _ in range(300)]
    text = " \n".join(values)
    found = {text[h.start:h.end] for h in scan(text, ("broad",))
             if h.rule == "high-entropy-slash-run"}
    assert len(set(values) - found) <= 15
    assert "high-entropy-slash-run" in redact("".join(("aws ", "wJalrXUtnFEMI/K7MDENG/bPxRfiCY",
                                                       "EXAMPLEKEY")), ("broad",))


def test_the_slash_run_leaves_paths_urls_digests_and_uuids_alone(engine_name):
    r = corpus.rng(12)
    hexd = "0123456789abcdef"
    words = "alpha beta gamma delta notes home moxi designs packages src tests".split()
    quiet = [
        "/" + "/".join(r.choice(words) for _ in range(12)),
        "/usr/lib/python3/site/packages/Something/Else/More/Things",
        "src/Moxi/Packages/Secrets/Tests/Test1/Corpus2/Data3/Files4",
        "see https://example.com/a/b/c/d/e/f/g/h/i/j/k/l/m/n/o/p/q/r/s",
        "https://github.com/moxihq/moxi/blob/main/packages/secrets/README.md",
        "/Users/Alex/Library/Application/Support/Code2/User/workspaceStorage/a1",
        "sha " + corpus.chars(r, 64, hexd) + "/" + corpus.chars(r, 40, hexd),
        "id " + "-".join(corpus.chars(r, n, hexd) for n in (8, 4, 4, 4, 12)),
        slash_secret(r, 24) + "//" + slash_secret(r, 24),
        corpus.chars(r, 50, corpus.ALNUM),
    ]
    for text in quiet:
        assert not [h for h in scan(text, ("broad",))
                    if h.rule == "high-entropy-slash-run"], text


def slash_hits(text, *, strict):
    return [text[h.start:h.end] for h in scan(text, ("broad",), strict=strict)
            if h.rule == "high-entropy-slash-run"]


# Each character a run may start after, beside the text's start: whitespace (ASCII and
# Unicode's), quotes, a backtick, = : ( [ { , < and >.
SLASH_LEADS = [" ", "\t", "\n", "\r", "\x0b", "\x0c", "\x85", "\xa0", " ", " ",
               " ", " ", " ", " ", " ", "　",
               '"', "'", "`", "=", ":", "(", "[", "{", ",", "<", ">"]


@pytest.mark.parametrize("strict", [False, True])
def test_the_slash_run_hits_alone_and_after_each_listed_character(engine_name, strict):
    r = corpus.rng(14)
    value = slash_secret(r)
    assert slash_hits(value, strict=strict) == [value]
    for lead in SLASH_LEADS:
        text = f"x{lead}{value} end"
        assert value in "".join(slash_hits(text, strict=strict)), repr(lead)
    for text in (f"FOO={value}", f"FOO={value}\n", f"https://example.test/p?a=1&sig={value}&b=2",
                 f'{{"k": "{value}"}}', f"key: {value}", f"<{value}>"):
        assert value in "".join(slash_hits(text, strict=strict)), text
        assert value not in redact(text, ("broad",), strict=strict), text


@pytest.mark.parametrize("strict", [False, True])
def test_the_slash_run_misses_a_value_after_a_dot_a_dash_or_an_underscore(engine_name, strict):
    r = corpus.rng(15)
    value = slash_secret(r)
    for lead in (".", "-", "_"):
        assert slash_hits(f"x{lead}{value} end", strict=strict) == [], lead


@pytest.mark.parametrize("strict", [False, True])
def test_the_slash_run_leaves_ci_links_document_links_hosts_and_hashes_alone(engine_name,
                                                                            strict):
    r = corpus.rng(16)
    sri = slash_secret(r, 64)
    # Each path mixes upper case, lower case and digits, so the same run written after a
    # space hits; only the character before it keeps the link or hash quiet.
    cases = [
        ("https://github.com/CodeOwner7/moxi/actions/runs/19283746501/job/54928374651",
         "".join(("com/CodeOwner7/moxi/actions/runs/", "19283746501/job/54928374651"))),
        ("https://github.com/CodeOwner7/moxi/actions/runs/19283746501",
         "".join(("com/CodeOwner7/moxi/actions/runs/", "19283746501"))),
        ("https://docs.google.com/document/d/1Xk9QzB7vLmN3pRtY5wA2sDfGhJ8kLzXcVbNm4QwErTy/edit",
         "".join(("com/document/d/1Xk9QzB7vLmN3pRtY5", "wA2sDfGhJ8kLzXcVbNm4QwErTy/edit"))),
        ("see https://ci-runner/Kx9mQ2vL7pR4tY8wB3nZ/Fj6hD1sA5gC0eU2iO9 now",
         "".join(("runner/Kx9mQ2vL7pR4tY8wB3nZ/", "Fj6hD1sA5gC0eU2iO9"))),
        (f'<script integrity="sha384-{sri}"></script>', sri),
    ]
    for text, run in cases:
        assert slash_hits(f"x {run} end", strict=strict), run
        assert slash_hits(text, strict=strict) == [], text


# -- no-hit cases ---------------------------------------------------------------------------

def every_placeholder():
    return [scan_mod.placeholder(rule) for rule in sorted(scan_mod.emittable())]


def test_ordinary_text_raises_no_hit(engine_name):
    r = corpus.rng(3)
    hexd = "0123456789abcdef"
    texts = [
        "commit " + corpus.chars(r, 40, hexd),
        "sha256 " + corpus.chars(r, 64, hexd),
        "id " + "-".join(corpus.chars(r, n, hexd) for n in (8, 4, 4, 4, 12)),
        "/srv/" + "/".join(corpus.chars(r, 9, "abcdefghij") for _ in range(12)) + ".txt",
        "Choose a strong password and keep the password manager locked.",
    ]
    for text in texts:
        assert scan(text, ("credentials", "broad", "personal-data")) == [], text


def test_every_placeholder_is_quiet(engine_name, names_config):
    names_config(words=["redacted", "pat", "github"])
    placeholders = every_placeholder()
    for text in placeholders + ["".join(placeholders), "\n".join(placeholders)]:
        assert scan(text, ("credentials", "broad", "personal-data")) == []
    # Placeholder text alone is opaque even to a path-only rule; a newline between two
    # placeholders is not placeholder text, so there the path-only hit is reported.
    for text in placeholders + ["".join(placeholders)]:
        assert scan(text, SETS, path="keys/a.p12") == []
    assert [h.rule for h in scan("\n".join(placeholders[:2]), SETS,
                                 path="keys/a.p12")] == ["pkcs12-file"]


# -- gitleaks' behaviour, on a small sets.json ---------------------------------------------

def pat(text):
    return {"pattern": text, "fallback": text}


def rule(rid, regex, *, keywords=(), entropy=0.0, group=0, path=None, allowlists=(),
         requires=()):
    return {"id": rid, "description": rid, "source": "local",
            "regex": pat(regex) if regex else None, "secretGroup": group,
            "entropy": entropy, "keywords": list(keywords),
            "path": pat(path) if path else None, "tags": [],
            "requires": [pat(x) for x in requires],
            "allowlists": list(allowlists)}


def allowlist(*, condition="OR", target="secret", regexes=(), paths=(), stopwords=()):
    return {"description": "", "condition": condition, "regexTarget": target,
            "regexes": [pat(x) for x in regexes], "paths": [pat(x) for x in paths],
            "stopwords": list(stopwords)}


@pytest.fixture(params=["re2", "re"])
def small(request, monkeypatch):
    """Install a small sets.json; yields run(text, path=None) -> [(rule, secret)]."""
    if request.param == "re2" and not HAS_RE2:
        pytest.skip("google-re2 is not installed")

    def install(rules, global_allowlists=(), broad=()):
        data = {"format": 1, "upstream": {"tag": "t", "commit": "c", "sha256": "s",
                                         "fetched": "d"},
                "allowlists": list(global_allowlists),
                "sets": {"credentials": {"title": "", "rules": list(rules), "dropped": []},
                         "broad": {"title": "", "rules": list(broad), "dropped": []}}}
        monkeypatch.setattr(scan_mod, "_sets", scan_mod.Sets(data))
        engine = eng_mod.Re2Engine(eng_mod.re2_module()) if request.param == "re2" \
            else eng_mod.ReEngine()

        def run(text, path=None, sets=("credentials",)):
            t = eng_mod.Text(text)
            found = scan_mod.run_gitleaks(t, sets, path, engine)
            return [(rid, text[s:e]) for name in sets for rid, s, e in found[name]]
        return run
    return install


def test_keywords_gate_a_rule(small):
    run = small([rule("r", r"zz[0-9]{4}", keywords=["magic"])])
    assert run("zz1234") == []
    assert run("MAGIC zz1234") == [("r", "zz1234")]


def test_entropy_drops_a_secret_at_the_floor_and_keeps_one_above(small):
    # "aabb" has entropy exactly 1.0.
    run = small([rule("r", r"v=([a-z]+)", entropy=1.0)])
    assert run("v=aabb") == []
    assert run("v=aabc") == [("r", "aabc")]


def test_the_secret_is_the_group_then_the_first_non_empty_group_then_the_match(small):
    run = small([rule("g2", r"k(a*)=(b+)(c*)", group=3), rule("first", r"x(y*)(z+)"),
                 rule("whole", r"w[0-9]+"), rule("over", r"o(p)", group=5)])
    assert run("k=bbccc") == [("g2", "ccc")]
    assert run("xzz") == [("first", "zz")]
    assert run("w42") == [("whole", "w42")]
    assert run("op") == []                # a secret group past the last group


def test_the_secret_comes_from_the_regex_run_again_on_the_trimmed_match(small):
    # gitleaks takes the groups from the regex run again on the match alone, its newlines
    # trimmed, not from the match in the text; so `$` and a missing newline decide there.
    run = small([rule("end", r"(t[a-z\\]+)(?:\s|\\r|$)"),
                 rule("nl", r"(?:\n|x)\w(\w+)", group=1),
                 rule("past", r"(?:\n|q)\w(\w+)", group=5)])
    # In the text the group must stop before the literal \r for `\\r` to match ahead of
    # "!"; alone, the group runs to the end and `$` matches.
    assert run("t = tab\\r!") == [("end", "tab\\r")]
    assert run("é tab\\r!") == [("end", "tab\\r")]
    # Alone, the trimmed match has no newline or "x", so the second run finds nothing and
    # the secret is the whole trimmed match, even for a secret group past the last.
    assert run("a\nbcde") == [("nl", "bcde"), ("past", "bcde")]
    assert run("é\nbcde") == [("nl", "bcde"), ("past", "bcde")]
    assert run("xbcde") == [("nl", "cde")]
    assert run("qbcde") == []                 # found again: a secret group past the last


def test_the_line_is_bounded_as_gitleaks_bounds_it(small):
    # Each case is what the gitleaks v8.30.1 binary reports on the same rule and text.
    run = small([rule("r", r"\n*tok_\w+(?:\nb)?"),
                 rule("anch", r"zed_\w+", allowlists=[allowlist(target="line",
                                                                regexes=[r"^zed_"])])])
    # A match that starts with newlines ends that many bytes early, so its line stops
    # before "b" and the mark after it is not on the line.
    assert run("x\n\ntok_abc\nb # gitleaks:allow") == [("r", "tok_abc\nb")]
    # Past the last newline the line runs from the start of the text.
    assert run("# gitleaks:allow\ntok_abcdef") == []
    assert run("# gitleaks:allow\ntok_abcdef\n") == [("r", "tok_abcdef")]
    # A line after the first starts with the newline before it, so `^` does not meet it.
    assert run("zed_one\nzed_two\nq") == [("anch", "zed_two")]


def test_gitleaks_line_spans():
    def line(text, start, s, e):
        t = eng_mod.Text(text)
        bounds = scan_mod.gitleaks_line(t, start, s, e)
        return bounds, scan_mod.line_text(t, bounds)

    assert line("ab tok cd", 3, 3, 6) == ((0, 9, 0), "ab tok cd")      # no newline
    assert line("a\nb tok\nc", 4, 4, 7) == ((1, 7, 0), "\nb tok")
    assert line("a\nb\ntok", 4, 4, 7) == ((0, 7, 0), "a\nb\ntok")      # past the last
    assert line("a\nb\ntok\rz", 4, 4, 7) == ((0, 7, 0), "a\nb\ntok")
    # "\n\ntok\n€" trimmed ends two bytes early: inside the euro sign, after one byte.
    assert line("x\n\ntok\n€", 1, 3, 8) == ((1, 8, 1), "\n\ntok\n�")


def test_a_jwt_takes_the_secret_gitleaks_takes(engine_name):
    # gitleaks v8.30.1 reports this jwt's secret with the literal \r after it: in the text
    # the group stops before it (Go's \s does not match the vertical tab), but run again on
    # the match alone the group takes it and `$` ends the match.
    token = ".".join(("ey7E1932wTWObj47iX59", "ey\\__p2c-\\B-9/0F\\\\9", "3mj-_y_z6\\\\J"))
    text = f"key = {token}\\r\x0b"
    hits = [h for h in scan(text, ("credentials",)) if h.rule == "jwt"]
    start = text.index(token)
    assert [(h.start, h.end) for h in hits] == [(start, start + len(token) + 2)]
    assert hits[0].fingerprint == scan_mod.fingerprint(token + "\\r")
    assert redact(text, ("credentials",)) == "key = [REDACTED:jwt]\x0b"


def test_global_and_rule_allowlists(small):
    run = small([rule("r", r"tok_([a-z0-9]+)", allowlists=[
                    allowlist(regexes=[r"^safe"]),
                    allowlist(target="line", regexes=[r"#\s*ok"]),
                    allowlist(condition="AND", target="match", regexes=[r"tok_"],
                              stopwords=["dummy"])])],
                global_allowlists=[allowlist(stopwords=["example"])])
    assert run("tok_abc123") == [("r", "abc123")]
    assert run("tok_safe1") == []                       # rule regex on the secret
    assert run("x = tok_abc123  # ok") == []            # line target
    assert run("tok_dummy9") == []                      # AND: match regex and stopword
    assert run("tok_example7") == []                    # global stopword
    run_and = small([rule("r", r"tok_([a-z0-9]+)", allowlists=[
        allowlist(condition="AND", regexes=[r"^zz"], paths=[r"^tests/"])])])
    assert run_and("tok_zz1") == [("r", "zz1")]          # AND needs the path too
    assert run_and("tok_zz1", "tests/a.txt") == []
    assert run_and("tok_aa1", "tests/a.txt") == [("r", "aa1")]


def test_a_secret_must_match_each_regex_a_rule_requires(small):
    run = small([rule("r", r"v=([a-z0-9]+)", requires=[r"[0-9]", r"^[a-z]"])])
    assert run("v=abc1") == [("r", "abc1")]
    assert run("v=abcd") == []                          # no digit
    assert run("v=1abc") == []                          # starts with a digit


def test_path_scoped_and_path_only_rules(small):
    run = small([rule("scoped", r"pw=([a-z]+)", path=r"\.ya?ml$"),
                 rule("file", None, path=r"\.p12$")])
    assert run("pw=abc") == []
    assert run("pw=abc", "a/b.txt") == []
    assert run("pw=abc", "a/b.yml") == [("scoped", "abc")]
    assert run("anything", "keys/a.p12") == [("file", "anything")]


def test_a_global_path_allowance_skips_the_text(small):
    run = small([rule("r", r"tok_([a-z]+)"), rule("file", None, path=r"\.p12$")],
                global_allowlists=[allowlist(paths=[r"^vendor/"])])
    assert run("tok_abc", "vendor/x.p12") == []
    assert run("tok_abc", "src/x.p12") == [("r", "abc"), ("file", "tok_abc")]


def test_gitleaks_allow_keeps_its_line_out_for_the_gitleaks_sets_only(engine_name,
                                                                     names_config):
    names_config(words=["quillfeather"])
    r = corpus.rng(4)
    token = corpus.github(r)
    marked = f"t = {token}  # gitleaks:allow quillfeather 123-45-6789"
    hits = scan(marked, SETS)
    assert not any(h.set in GITLEAKS for h in hits)
    assert {"private-names", "personal-data"} <= {h.set for h in hits}
    assert any(h.rule == "github-pat" for h in scan(f"t = {token}\n# gitleaks:allow",
                                                   ("credentials",)))


def test_scan_keeps_what_the_mark_and_the_line_allowlists_keep(engine_name):
    r = corpus.rng(57)
    token = corpus.github(r)
    assert not any(h.set in GITLEAKS for h in scan(
        '{"text": "t = ' + token + '  # gitleaks:allow"}', GITLEAKS))
    for form, path in corpus.LINE_ALLOWED:
        text = form.format(value=corpus.generic_value(r))
        assert scan(text, ("broad",), path=path) == [], form
        # Without the line, the same value is a hit.
        assert any(h.rule == "generic-api-key" for h in scan(
            text.split(" ")[-1].strip('"'), ("broad",), path=path)), form


def test_scan_reads_past_see_through_characters_and_still_keeps_the_mark(engine_name):
    token = corpus.github(corpus.rng(58))
    chars = corpus.see_through()
    lines = ["k " + corpus.split(token, c) + " end" for c in chars]
    hits = [h for h in scan("\n".join(lines), ("credentials",)) if h.rule == "github-pat"]
    assert [h.line for h in hits] == list(range(1, len(chars) + 1))
    for h, c in zip(hits, chars):
        line_start = sum(len(x) + 1 for x in lines[:h.line - 1])
        assert (h.start - line_start, h.end - line_start) == (2, 2 + len(token) + 1)
        assert h.fingerprint == scan_mod.fingerprint(token)
    marked = "t = " + corpus.split(token, "\u200b") + "  # gitleaks:allow"
    assert scan(marked, ("credentials",)) == []
    # A token no character splits gives the same hit as without one beside it.
    plain = scan("x " + token, ("credentials",))
    assert [(h.start, h.end) for h in scan("x " + token + "\r\u200b", ("credentials",))] \
        == [(h.start, h.end) for h in plain]


# -- hits -----------------------------------------------------------------------------------

def test_a_hit_holds_no_secret_and_its_repr_shows_none(engine_name):
    r = corpus.rng(5)
    token = corpus.github(r)
    text = f"x {token}"
    (hit,) = scan(text, ("credentials",))
    assert token not in repr(hit) and token not in str(hit.__slots__)
    assert text[hit.start:hit.end] == token and hit.line == 1
    assert hit.fingerprint == scan_mod.fingerprint(token)
    assert hit.fingerprint.startswith("sha256:") and len(hit.fingerprint) == 23
    with pytest.raises(AttributeError):
        hit.rule = "x"


def test_known_values_come_first_and_an_empty_one_is_ignored(engine_name):
    text = "pass the value s3cr3t-value along, s3cr3t-value again"
    hits = scan(text, ("credentials",), known=["s3cr3t-value", ""])
    assert [h.rule for h in hits] == ["known", "known"]
    assert [text[h.start:h.end] for h in hits] == ["s3cr3t-value"] * 2


def test_sets_are_required_and_checked():
    with pytest.raises(ValueError):
        scan("x", ("nope",))
    with pytest.raises(ValueError):
        scan("x", "credentials")
    with pytest.raises(TypeError):
        scan(b"x", ("credentials",))
    assert scan("x", ()) == []


def test_any_text_scans_including_escaped_bytes(engine_name):
    r = corpus.rng(6)
    token = corpus.github(r)
    raw = b"caf\xc3\xa9 \xff\xfe " + token.encode() + b" \x80"
    text = raw.decode("utf-8", "surrogateescape")
    (hit,) = scan(text, ("credentials",))
    assert text[hit.start:hit.end] == token
    out = redact(text, ("credentials",))
    assert out.encode("utf-8", "surrogateescape") == \
        b"caf\xc3\xa9 \xff\xfe [REDACTED:github-pat] \x80"


def test_hits_are_sorted_and_a_pair_on_one_span_both_come_back(engine_name):
    r = corpus.rng(8)
    text = f"token = {corpus.github(r)}\nb = {corpus.stripe(r)}"
    hits = scan(text, ("credentials", "broad"))
    assert [h.start for h in hits] == sorted(h.start for h in hits)
    assert {"github-pat", "generic-api-key"} <= {h.rule for h in hits}


def test_describe_counts_the_sets():
    info = {i.name: i for i in describe()}
    assert set(info) == set(SETS)
    assert len(info["credentials"].rules) == 236 and len(info["broad"].rules) == 4
    assert info["credentials"].pin["tag"] == "v8.30.1"
    assert info["credentials"].dropped == ()


# -- scan_lines -----------------------------------------------------------------------------

def test_scan_lines_maps_hits_back_to_path_and_line(engine_name):
    r = corpus.rng(9)
    a, b = corpus.github(r), corpus.stripe(r)
    triples = [("src/a.py", 10, "x = 1"), ("docs/b.md", 3, "token " + b + " end"),
               ("src/a.py", 12, f"y = {a}"), ("keys/c.p12", 7, "first"),
               ("keys/c.p12", 9, "second")]
    hits = scan_lines(triples, ("credentials",))
    got = {(h.path, h.line, h.hit.rule) for h in hits}
    assert ("src/a.py", 12, "github-pat") in got
    assert ("docs/b.md", 3, "stripe-access-token") in got
    assert ("keys/c.p12", 7, "pkcs12-file") in got
    for h in hits:
        line = dict(((p, n), t) for p, n, t in triples)[(h.path, h.line)]
        if h.hit.rule == "github-pat":
            assert line[h.hit.start:h.hit.end] == a
    assert isinstance(hits[0].hit, Hit)


# -- the import -----------------------------------------------------------------------------

def test_the_import_pulls_in_no_engine_config_or_stdnum():
    code = ("import sys, moxi_secrets; "
            "print(sorted(m for m in ('re2', 'moxi.config', 'stdnum') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True)
    assert out.stdout.strip() == "[]"


#: Every module `import moxi_secrets` may load beyond what the interpreter already has.
#: The import's cost is these modules; one more here is a cost someone chose. hashlib,
#: pathlib, datetime and typing load at first use instead.
IMPORT_LOADS = frozenset({
    "moxi_secrets", "moxi_secrets._folds", "moxi_secrets.allow", "moxi_secrets.chat",
    "moxi_secrets.engine",
    "moxi_secrets.names", "moxi_secrets.paths", "moxi_secrets.scan",
    "__future__", "bisect", "_bisect", "collections.abc", "copyreg", "enum", "fnmatch",
    "json",
    "json.decoder", "json.encoder", "json.scanner", "_json", "platform", "re",
    "re._casefix", "re._compiler", "re._constants", "re._parser", "_sre", "struct",
    "_struct",
    # What those modules import in turn. A Linux venv's startup (its `site`) has loaded
    # these already, so the import adds none of them there; under `python -S` none are
    # loaded, and on Windows the import loads them itself. From 3.14 `types` imports
    # `_types`.
    "operator", "_operator", "collections", "_collections", "functools", "_functools",
    "itertools", "keyword", "types", "_types", "reprlib",
    # On Windows `platform` loads `_wmi`, and `fnmatch` loads `posixpath`, which is not
    # `os.path` there.
    *(("_wmi", "posixpath") if sys.platform == "win32" else ()),
})


def test_the_import_loads_only_the_modules_it_names():
    code = ("import sys\nbefore = set(sys.modules)\nimport moxi_secrets\n"
            "print('\\n'.join(sorted(set(sys.modules) - before)))\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True)
    loaded = set(out.stdout.split())
    # The interpreter may have some of these already at startup, so a module may be
    # missing from what the import loads, but none may be added.
    assert loaded - IMPORT_LOADS == set()
    assert {m for m in loaded if m.startswith("moxi_secrets")} == {
        m for m in IMPORT_LOADS if m.startswith("moxi_secrets")}

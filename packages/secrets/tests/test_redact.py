"""Redaction: no secret survives and redact is idempotent, as a seeded fuzz over every
set, plus the line step, the whole-text step, path-only hits, merging, `known` and the
caller's bytes.

The fuzz, whose texts hold allow marks, line-allowlist text and see-through characters,
checks each text three ways: the result scans empty with the same arguments, under
`scan` and under `redact`'s own rules, redacting the result changes nothing, and the
result equals a reference model of the documented mechanism (up to three passes of
replacement, overlapping spans merged and labelled by the first, a span that ends
inside a run of its rule's value characters carried to the end of that run, then the
line step, then the whole text) that tracks which of the original characters survive.
In the model no character of any hit `redact` acts on survives, so where the two agree,
none survives in `redact`'s result either.
"""

from __future__ import annotations

import importlib
import inspect
import string
import sys
from bisect import bisect_right

import corpus
import pytest

import moxi_secrets
from moxi_secrets import REDACT_VERSION, SETS, Allowlist, chat_redact, fallback, redact, scan

scan_mod = importlib.import_module("moxi_secrets.scan")

P12 = "keys/a.p12"
GITLEAKS = ("credentials", "broad")

#: Texts per engine in the suite. The design's full run is 80,000.
FUZZ_TEXTS = 300


def ph(rule):
    return scan_mod.placeholder(rule)


def rule_words():
    return sorted({w for rid in scan_mod.load_sets().rule_ids() for w in rid.split("-")})


@pytest.fixture
def fuzz_names(names_config):
    names_config(words=["redacted", "pat", "github", *rule_words()])


@pytest.fixture
def count_scans(monkeypatch):
    """Counts the scans redact makes: count_scans() -> the count since the last call."""
    real = scan_mod._seen_hits
    seen = [0]

    def counting(*args, **kwargs):
        seen[0] += 1
        return real(*args, **kwargs)
    monkeypatch.setattr(scan_mod, "_seen_hits", counting)

    def take():
        n, seen[0] = seen[0], 0
        return n
    return take


# -- the reference model --------------------------------------------------------------------

def _replace(text, origin, hits):
    out, keep, at = [], [], 0
    for start, end, rule in scan_mod._replacement_spans(text, hits):
        out.append(text[at:start])
        keep.extend(origin[at:start])
        out.append(ph(rule))
        keep.extend([None] * len(ph(rule)))
        at = end
    out.append(text[at:])
    keep.extend(origin[at:])
    return "".join(out), keep


def _replace_lines(text, origin, hits):
    lines = text.split("\n")
    starts, at = [], 0
    for line in lines:
        starts.append(at)
        at += len(line) + 1
    labels = {}
    for h in sorted(hits, key=lambda h: h.start):
        first = bisect_right(starts, h.start) - 1
        last = bisect_right(starts, max(h.start, h.end - 1)) - 1
        for k in range(first, last + 1):
            labels.setdefault(k, h.rule)
    out, keep = [], []
    for k, line in enumerate(lines):
        if k:
            out.append("\n")
            keep.append(origin[starts[k] - 1])
        if k in labels:
            out.append(ph(labels[k]))
            keep.extend([None] * len(ph(labels[k])))
        else:
            out.append(line)
            keep.extend(origin[starts[k]:starts[k] + len(line)])
    return "".join(out), keep


def redact_hits(text, sets, *, path=None, known=()):
    """The hits `redact` acts on: `scan`'s, with no mark or line allowlist keeping one."""
    return scan_mod._seen_hits(text, scan_mod._set_names(sets), path, None, tuple(known),
                               keep_marked=False)


def model(text, sets, **kw):
    """(result, origin of each result character or None, hits of the first scan, step)."""
    current, origin = text, list(range(len(text)))
    first = None
    for step in range(3):
        hits = redact_hits(current, sets, **kw)
        if first is None:
            first = hits
        if not hits:
            return current, origin, first, step
        current, origin = _replace(current, origin, hits)
    hits = redact_hits(current, sets, **kw)
    if not hits:
        return current, origin, first, 3
    current, origin = _replace_lines(current, origin, hits)
    hits = redact_hits(current, sets, **kw)
    if not hits:
        return current, origin, first, "line"
    out = ph(hits[0].rule)
    return out, [None] * len(out), first, "whole"


# -- the fuzz -------------------------------------------------------------------------------

SEPS = (" ", "", "\n", ": ", "'", "=", "\t", " \n", ",", "\r\n", "\u200b")
#: Text beside a secret that keeps it out of `scan` and never out of `redact`.
BESIDE = (" # gitleaks:allow", "RUN --mount=type=secret,id=a ", "import { a } from 'b'; ")


class Fuzz:
    def __init__(self, seed):
        self.r = corpus.rng(seed)
        self.ids = sorted(scan_mod.emittable())
        self.words = rule_words()
        self.secrets = []

    def secret(self):
        r = self.r
        kind = r.randrange(9)
        if kind < 3:
            make, _ = r.choice(corpus.CREDENTIALS)
            value = make(r)
        elif kind == 3:
            value = r.choice((corpus.password_assignment, corpus.bearer, corpus.curl_user,
                              corpus.url_credential))(r)
        elif kind == 4:
            value = corpus.grouped(corpus.card(r, 16, r.choice("456")),
                                   sep=r.choice(" -"))
        elif kind == 5:
            value = corpus.grouped(corpus.iban(r, "DE", 22))
        elif kind == 6:
            value = f"{r.randrange(1, 666):03d}-{r.randrange(1, 99):02d}-" \
                    f"{r.randrange(1, 9999):04d}"
        elif kind == 7:
            value = corpus.key_header()
        else:
            value = corpus.url_credential(r, "admin")
        self.secrets.append(value)
        return value

    def placeholder(self):
        r = self.r
        kind = r.randrange(4)
        if kind == 0:
            return ph(r.choice(self.ids))
        if kind == 1:
            return ph(r.choice(("a", "x", "REDACTED", "github pat", "")))
        if kind == 2:
            return ph(corpus.chars(r, r.randrange(8, 40), "0123456789abcdef"))
        return ph(self.secret())                       # a secret dressed as a placeholder

    def word(self):
        r = self.r
        return r.choice(("redacted", "pat", "github", "REDACTED", "Pat", r.choice(self.words),
                         corpus.chars(r, r.randrange(2, 9), string.ascii_lowercase)))

    def piece(self):
        r = self.r
        kind = r.randrange(11)
        if kind <= 1:
            return self.secret()
        if kind == 2:
            return self.placeholder()
        if kind == 3:                                  # a placeholder inside a secret
            s = self.secret()
            k = r.randrange(len(s) + 1)
            return s[:k] + self.placeholder() + s[k:]
        if kind == 4:                                  # glued on either side
            return self.placeholder() + self.secret() + self.placeholder() * r.randrange(2)
        if kind == 5:                                  # several curl -u on one line
            return " ".join(corpus.curl_user(r) for _ in range(r.randrange(2, 5)))
        if kind == 6:
            return "\udcff\udc80café\udcc3"         # escaped bytes and non-ASCII
        if kind == 7:                                  # a mark or a line allowlist's text
            return r.choice(BESIDE)
        if kind == 8:                                  # split by a see-through character
            s = self.secret()
            return corpus.split(s, r.choice(corpus.see_through()), r.randrange(len(s) + 1))
        return " ".join(self.word() for _ in range(r.randrange(1, 4)))

    def text(self):
        r = self.r
        n = r.choice((0, 1, 2, 3, 4, 6, 8))
        out = []
        for i in range(n):
            if i:
                out.append(r.choice(SEPS))
            out.append(self.piece())
        return "".join(out)

    def known(self, text):
        r = self.r
        kind = r.randrange(6)
        if kind == 0 and text:
            a = r.randrange(len(text))
            return [text[a:a + r.randrange(1, 14)]]
        if kind == 1 and self.secrets:
            return [r.choice(self.secrets), ""]
        if kind == 2:
            return [""]
        return []

    def sets(self):
        r = self.r
        if r.random() < 0.4:
            return SETS
        return tuple(s for s in SETS if r.random() < 0.5) or (r.choice(SETS),)

    def path(self):
        return self.r.choice((None, None, P12, "src/app.py"))


def test_redaction_fuzz(engine_name, fuzz_names, count_scans):
    fuzz = Fuzz(80 if engine_name == "re2" else 81)
    steps = {}
    texts = [""] + [fuzz.text() for _ in range(FUZZ_TEXTS - 1)]
    for t in texts:
        sets, path = fuzz.sets(), fuzz.path()
        kw = {"path": path, "known": fuzz.known(t)}
        count_scans()
        out = redact(t, sets, **kw)
        assert count_scans() <= 5
        assert scan(out, sets, **kw) == [], (t, kw)
        assert redact_hits(out, sets, **kw) == [], (t, kw)
        assert redact(out, sets, **kw) == out, (t, kw)
        expected, origin, hits, step = model(t, sets, **kw)
        assert out == expected, (t, kw)
        steps[step] = steps.get(step, 0) + 1
        survived = {i for i in origin if i is not None}
        for h in hits:
            assert not survived & set(range(h.start, h.end)), (t, kw, h)
        if any(scan_mod._path_only(h) for h in hits):
            # A reported path-only hit makes the whole text one placeholder.
            one = scan_mod._PLACEHOLDER.fullmatch(out)
            assert one and one.group(1) in fuzz.ids, (t, kw, out)
        count_scans()
    # The fuzz reaches texts with hits and texts that need a second pass.
    assert steps.get(0, 0) and steps.get(1, 0) and steps.get(2, 0), steps


# -- the steps ------------------------------------------------------------------------------

def test_a_text_that_needs_the_line_step(engine_name, names_config, count_scans):
    # Each replacement leaves a "]" next to the following "x", which hits again.
    names_config(anywhere=["]x"])
    text = "keep this\n" + ph("jwt") + "xxxxx\nand this"
    count_scans()
    out = redact(text, ("private-names",))
    assert out == "keep this\n" + ph("private-name") + "\nand this"
    assert count_scans() == 5
    assert scan(out, ("private-names",)) == []


def test_a_text_that_needs_the_whole_text_step(engine_name, names_config, count_scans):
    # The line step leaves two placeholder lines, and "] [" spans the newline between.
    names_config(anywhere=["]x", "] ["])
    text = ph("jwt") + "xxxxx\n" + ph("jwt") + "xxxxx"
    count_scans()
    out = redact(text, ("private-names",))
    assert out == ph("private-name")
    assert count_scans() == 5
    assert redact(out, ("private-names",)) == out


# -- path-only hits -------------------------------------------------------------------------

@pytest.mark.parametrize("sets", [("credentials",), SETS])
def test_a_path_only_hit_redacts_to_one_placeholder(engine_name, fuzz_names, sets):
    for text in ("x", "", "two\nlines with ghp", ph("jwt") + "\n"):
        out = redact(text, sets, path=P12)
        assert out == ph("pkcs12-file"), text
        assert scan(out, sets, path=P12) == []
        assert redact(out, sets, path=P12) == out


def test_a_placeholder_naming_what_secrets_cannot_emit_is_ordinary_text(engine_name,
                                                                         names_config):
    # Only a placeholder secrets could have written is opaque: a secret wrapped as one
    # (a token, a private name, a known value) is still reported and redacted.
    names_config(words=["alexa quill"])
    token = corpus.github(corpus.rng(43))
    value = "kv-" + corpus.chars(corpus.rng(44), 12)
    for inside, sets, known, rule in ((token, ("credentials",), (), "github-pat"),
                                      ("Alexa Quill", ("private-names",), (), "private-name"),
                                      (value, ("credentials",), (value,), "known")):
        text = f"a {ph(inside)} b"
        hits = scan(text, sets, known=known)
        assert [(h.rule, text[h.start:h.end]) for h in hits] == [(rule, inside)], rule
        out = redact(text, sets, known=known)
        assert inside not in out and out == f"a [REDACTED:{ph(rule)}] b", rule


def test_placeholder_only_text_comes_back_unchanged(engine_name, fuzz_names, count_scans):
    every = [ph(rule) for rule in sorted(scan_mod.emittable())]
    for text in every + ["".join(every)]:
        count_scans()
        assert redact(text, SETS, path=P12) == text
        assert count_scans() == 1


# -- merging, known, the caller's text ------------------------------------------------------

def test_overlapping_spans_merge_labelled_by_the_first(engine_name):
    text = "xx abcdefghi yy"
    assert redact(text, ("credentials",), known=["abcdef", "defghi"]) == \
        "xx " + ph("known") + " yy"
    token = corpus.github(corpus.rng(40))
    assert redact("id=" + token + " end", ("credentials",), known=["id=" + token[:4]]) == \
        ph("known") + " end"
    # Touching spans stay two placeholders.
    assert redact("abcdef", ("credentials",), known=["abc", "def"]) == ph("known") * 2


def test_known_values_come_first(engine_name):
    token = corpus.github(corpus.rng(41))
    assert redact(f"x {token}", ("credentials",)) == "x " + ph("github-pat")
    assert redact(f"x {token}", ("credentials",), known=[token]) == "x " + ph("known")


def test_an_empty_known_value_is_ignored(engine_name):
    assert redact("abc", ("credentials",), known=[""]) == "abc"
    assert redact("", ("credentials",), known=[""]) == ""


def test_text_outside_hits_is_unchanged_including_escaped_bytes(engine_name):
    r = corpus.rng(42)
    token = corpus.stripe(r)
    raw = (b"\xef\xbb\xbfline \xff one\r\n\tcaf\xc3\xa9 " + token.encode() +
           b"\r\nend \x80\xfe")
    text = raw.decode("utf-8", "surrogateescape")
    out = redact(text, ("credentials",))
    assert out.encode("utf-8", "surrogateescape") == raw.replace(
        token.encode(), b"[REDACTED:stripe-access-token]")


def test_redact_takes_no_mask():
    assert "mask" not in inspect.signature(redact).parameters
    with pytest.raises(TypeError):
        redact("x", ("credentials",), mask="{rule}")


@pytest.fixture
def dead_worker(monkeypatch, fallback_engine, tmp_path):
    fallback.shutdown()
    monkeypatch.setattr(fallback, "command",
                        lambda: [str(tmp_path / "no-such-python"), "-c", "pass"])
    yield
    fallback.shutdown()


def test_a_worker_that_will_not_start_gives_one_placeholder(dead_worker):
    for text in ("hello", "two\nlines", ""):
        assert redact(text, GITLEAKS) == ph("unscanned"), text
    assert redact("a\nb", ("credentials",), path=P12) == ph("unscanned")
    assert sys.modules.get("re2") is None


def test_a_dead_worker_makes_a_text_with_a_see_through_character_unscanned(dead_worker):
    text = "a " + corpus.split("value", "\u200b") + "\nb"
    assert redact(text, GITLEAKS) == ph("unscanned")
    # The copy's unscanned hit is the text's own: one per set, not two.
    assert [(h.set, h.rule) for h in scan(text, GITLEAKS)] == [
        ("credentials", "unscanned"), ("broad", "unscanned")]


def test_the_copy_does_not_ask_the_worker_again_for_a_set_left_unscanned(dead_worker,
                                                                         monkeypatch):
    real, asked = fallback.scan, []

    def counting(t, set_names, *args, **kwargs):
        asked.append(tuple(set_names))
        return real(t, set_names, *args, **kwargs)
    monkeypatch.setattr(fallback, "scan", counting)
    for text in ("a " + corpus.split("value", "​"), '{\\"key\\":\\"value\\"}'):
        asked.clear()
        assert [(h.set, h.rule) for h in scan(text, GITLEAKS)] == [
            ("credentials", "unscanned"), ("broad", "unscanned")]
        assert asked == [GITLEAKS], text


# -- nothing beside a secret keeps it -------------------------------------------------------

def test_the_allow_mark_keeps_nothing_out_of_redact(engine_name):
    token = corpus.github(corpus.rng(50))
    text = '{"role": "user", "text": "t = ' + token + '  # gitleaks:allow"}'
    out = redact(text, GITLEAKS)
    assert token not in out
    assert out == '{"role": "user", "text": "t = ' + ph("github-pat") + '  # gitleaks:allow"}'


def test_a_line_allowlist_keeps_nothing_out_of_redact(engine_name):
    r = corpus.rng(51)
    for form, path in corpus.LINE_ALLOWED:
        value = corpus.generic_value(r)
        text = form.format(value=value)
        out = redact(text, ("broad",), path=path)
        assert value.split("=")[1] not in out, form
        assert ph("generic-api-key") in out, form
        assert redact(out, ("broad",), path=path) == out, form


# -- see-through characters -----------------------------------------------------------------

def test_every_see_through_character_splits_no_token(engine_name):
    token = corpus.github(corpus.rng(52))
    chars = corpus.see_through()
    text = "\n".join("k" + str(i) + " " + corpus.split(token, c) + " end"
                     for i, c in enumerate(chars))
    out = redact(text, ("credentials",))
    assert out == "\n".join("k" + str(i) + " " + ph("github-pat") + " end"
                            for i in range(len(chars)))


def test_tab_newline_and_spaces_are_not_read_past(engine_name):
    token = corpus.github(corpus.rng(53))
    for c in corpus.NOT_SEEN:
        text = "k " + corpus.split(token, c) + " end"
        assert redact(text, ("credentials",)) == text, hex(ord(c))


def test_a_split_token_at_either_end_takes_in_the_characters_there(engine_name):
    token = corpus.github(corpus.rng(54))
    z = "\u200b"
    every = z + z.join(token) + "\u00ad"
    assert redact("a " + every + " b", ("credentials",)) == \
        "a " + z + ph("github-pat") + "\u00ad b"
    assert redact(z + corpus.split(token, z) + " tail", ("credentials",)) == \
        ph("github-pat") + " tail"
    assert redact("head " + corpus.split(token, z) + z, ("credentials",)) == \
        "head " + ph("github-pat")
    for one in (corpus.split(token, z), every, z + z.join(token)):
        assert redact(one, ("credentials",)) == ph("github-pat")


def test_an_allowlist_line_keeps_a_split_value_and_a_split_known_value_is_found(engine_name):
    token = corpus.github(corpus.rng(55))
    allow = Allowlist.from_text("\t".join(("*", "credentials/github-pat",
                                           scan_mod.fingerprint(token), "2026-11-20",
                                           "a test value")) + "\n")
    text = "k " + corpus.split(token, "\u200b") + " end"
    assert redact(text, ("credentials",), allow=allow) == text
    assert redact(text, ("credentials",)) == "k " + ph("github-pat") + " end"
    value = "kv-" + corpus.chars(corpus.rng(56), 12)
    assert redact("x " + corpus.split(value, "\u200b", 5) + " y", ("credentials",),
                  known=[value]) == "x " + ph("known") + " y"


def test_a_split_value_that_overlaps_its_own_whole_copy_is_redacted_whole(engine_name):
    # The value starts and ends with the same two characters, so two copies of it can
    # share them; the first copy is split, the second is whole in the text.
    r = corpus.rng(57)
    border, middle = "Q7", corpus.chars(r, 20)
    value = border + middle + border
    text = border + corpus.split(middle, "​") + border + middle + border
    assert redact(text, ("credentials",), known=[value]) == ph("known")
    assert [(h.start, h.end) for h in scan(text, ("credentials",), known=[value])] == [
        (0, len(value) + 1), (len(value) - 1, len(text))]


@pytest.mark.parametrize("border", ["\x0b", "\r"])
def test_a_split_token_keeps_the_boundary_a_whitespace_like_character_gives(engine_name,
                                                                            border):
    # Stripe's rule needs a word boundary before the key; with the vertical tab or the
    # lone carriage return removed, "abc" would run into it.
    token = corpus.stripe(corpus.rng(58))
    text = "abc" + border + corpus.split(token, "​", 12) + " end"
    assert redact(text, ("credentials",)) == \
        "abc" + border + ph("stripe-access-token") + " end"
    whole = "abc" + border + token + " end"
    assert [(h.rule, h.start, h.end) for h in scan(whole, ("credentials",))] == [
        ("stripe-access-token", 4, 4 + len(token))]
    assert redact(whole, ("credentials",)) == \
        "abc" + border + ph("stripe-access-token") + " end"


@pytest.mark.parametrize("border", ["\u200b", "\u00ad", "\x01", "\x7f"])
@pytest.mark.parametrize("position", [12, 3])
def test_a_split_token_after_a_word_and_a_see_through_character_is_redacted(engine_name,
                                                                           border,
                                                                           position):
    # Removed, the character before the key would run "abc" into it, and Stripe's rule
    # needs a word boundary there; the key's keyword after it keeps the two apart. At 3
    # the split falls inside that keyword.
    token = corpus.stripe(corpus.rng(59))
    text = "abc" + border + corpus.split(token, "\u200b", position) + " end"
    out = redact(text, ("credentials",))
    assert out == "abc" + border + ph("stripe-access-token") + " end"
    assert redact(out, ("credentials",)) == out
    assert [(h.rule, h.start, h.end) for h in scan(text, ("credentials",))] == [
        ("stripe-access-token", 4, 5 + len(token))]
    assert scan(text + " # gitleaks:allow", ("credentials",)) == []
    assert redact(text + " # gitleaks:allow", ("credentials",)) == \
        "abc" + border + ph("stripe-access-token") + " end # gitleaks:allow"
    whole = "abc" + border + token + " end"
    assert [(h.rule, h.start, h.end) for h in scan(whole, ("credentials",))] == [
        ("stripe-access-token", 4, 4 + len(token))]


# -- escaped quotes -------------------------------------------------------------------------

def json_escaped(text, times=1):
    """`text` as JSON writes it inside a string, `times` deep."""
    for _ in range(times):
        text = text.replace("\\", "\\\\").replace('"', '\\"')
    return text


def generic_json_value(r):
    """A value broad's generic-api-key finds after `"api_key":` in plain JSON."""
    while True:
        value = corpus.chars(r, 24)
        if [h.rule for h in scan('{"api_key":"' + value + '"}', ("broad",))] == [
                "generic-api-key"]:
            return value


@pytest.fixture
def count_copies(monkeypatch):
    """Counts the copies the scan reads: count_copies() -> the count since the last call."""
    real = scan_mod._copy_hits
    seen = [0]

    def counting(*args, **kwargs):
        seen[0] += 1
        return real(*args, **kwargs)
    monkeypatch.setattr(scan_mod, "_copy_hits", counting)

    def take():
        n, seen[0] = seen[0], 0
        return n
    return take


#: Rules that need a quote, whitespace, `;` or the end after the key: (rule, sets, a
#: value it finds, the JSON key before the value).
ESCAPED_RULES = (
    ("stripe-access-token", ("credentials",), corpus.stripe, "key"),
    ("gcp-api-key", ("credentials",), corpus.google_api, "key"),
    ("generic-api-key", ("broad",), generic_json_value, "api_key"),
)


@pytest.mark.parametrize("rule, sets, make, key", ESCAPED_RULES,
                         ids=[e[0] for e in ESCAPED_RULES])
@pytest.mark.parametrize("form", ["plain", "escaped once", "escaped twice",
                                  "single quotes escaped"])
def test_a_key_before_an_escaped_quote_is_found_and_replaced_alone(engine_name, rule, sets,
                                                                   make, key, form):
    value = make(corpus.rng(60))
    plain = '{"' + key + '":"' + value + '"}'
    text = {"plain": plain,
            "escaped once": json_escaped(plain),
            "escaped twice": json_escaped(plain, 2),
            "single quotes escaped": plain.replace('"', "\\'")}[form]
    at = text.index(value)
    assert [(h.rule, h.start, h.end) for h in scan(text, sets)] == [
        (rule, at, at + len(value))]
    out = redact(text, sets)
    assert out == text.replace(value, ph(rule))
    assert redact(out, sets) == out


def test_a_key_the_text_already_matches_gives_one_hit(engine_name, count_copies):
    value = corpus.stripe(corpus.rng(61))
    text = '{"key":"' + value + '"} ' + json_escaped('{"note":"x"}')
    count_copies()
    assert [(h.rule, h.start, h.end) for h in scan(text, ("credentials",))] == [
        ("stripe-access-token", 8, 8 + len(value))]
    assert count_copies() == 1


def test_the_allow_mark_keeps_an_escaped_key_out_of_scan_and_not_out_of_redact(
        engine_name):
    value = corpus.stripe(corpus.rng(62))
    for text in ('{"key":"' + value + '"}  # gitleaks:allow',
                 json_escaped('{"key":"' + value + '"}') + "  # gitleaks:allow"):
        assert scan(text, ("credentials",)) == [], text
        assert redact(text, ("credentials",)) == \
            text.replace(value, ph("stripe-access-token")), text


def test_a_split_token_and_an_escaped_key_are_found_in_one_copy_and_the_split_alone(
        engine_name, count_copies):
    # One copy removes both kinds; a second removes the see-through characters alone.
    r = corpus.rng(63)
    token, value = corpus.github(r), corpus.stripe(r)
    text = "a " + corpus.split(token, "​") + " " + json_escaped(
        '{"key":"' + value + '"}')
    count_copies()
    assert [h.rule for h in scan(text, ("credentials",))] == [
        "github-pat", "stripe-access-token"]
    assert count_copies() == 2
    out = redact(text, ("credentials",))
    assert out == "a " + ph("github-pat") + " " + json_escaped(
        '{"key":"' + ph("stripe-access-token") + '"}')


@pytest.mark.parametrize("sep", ["\\'", '\\"'])
def test_a_split_run_after_an_escaped_quote_keeps_its_own_boundary(engine_name, sep):
    # high-entropy-run takes a boundary character on each side. With the backslash
    # removed, the one quote between the runs is the first match's, and the second run,
    # whole only once the zero-width space is removed, needs the copy without the
    # see-through characters alone.
    r = corpus.rng(65)
    one, two = corpus.chars(r, 44), corpus.chars(r, 44)
    text = "x " + one + sep + corpus.split(two, "​", 20) + " y"
    assert [(h.rule, h.start, h.end) for h in scan(text, ("broad",))] == [
        ("high-entropy-run", 2, 46), ("high-entropy-run", 48, 93)]


@pytest.mark.parametrize("before", ["\\n", "\\\\x", '"', "\\ "])
def test_a_backslash_before_anything_but_a_quote_builds_no_copy(engine_name,
                                                                count_copies, before):
    value = corpus.stripe(corpus.rng(64))
    text = "a " + before + " " + value + " " + before + "end"
    count_copies()
    assert [h.rule for h in scan(text, ("credentials",))] == ["stripe-access-token"]
    assert count_copies() == 0


# -- a run of value characters ---------------------------------------------------------

def _bare(text):
    """`text` with placeholders removed, so a slice of a value can be looked for."""
    return scan_mod._PLACEHOLDER.sub("", text)


def _slices_left(value, out, size=8):
    """Whether any `size`-character slice of `value` stands outside a placeholder."""
    bare = _bare(out)
    return any(value[i:i + size] in bare for i in range(0, len(value) - size + 1))


def _whole_or_untouched(text, value, sets, *, strict):
    """A redacted text holds no slice of `value`; an unredacted text is `text`."""
    out = redact(text, sets, strict=strict)
    if scan_mod._PLACEHOLDER.search(out):
        assert not _slices_left(value, out), out
    else:
        assert out == text, out
    return out


@pytest.mark.parametrize("strict", [False, True])
def test_a_github_value_is_replaced_to_the_end_of_its_run(engine_name, strict):
    # The rule takes 36 letters and digits. What follows in the same run is part of
    # the replacement; the scan's hit stays on the 36.
    body = corpus.chars(corpus.rng(70), 36)
    extra = corpus.chars(corpus.rng(71), 12)
    text = "ghp_" + body + extra + " end"
    assert [(h.rule, h.start, h.end) for h in scan(text, ("credentials",), strict=strict)] == [
        ("github-pat", 0, 40)]
    assert redact(text, ("credentials",), strict=strict) == ph("github-pat") + " end"


@pytest.mark.parametrize("strict", [False, True])
def test_a_long_run_after_a_token_is_replaced_and_what_follows_its_break_stays(engine_name,
                                                                              strict):
    token = "ghp_" + corpus.chars(corpus.rng(90), 36)
    # Short enough that the fallback's strict broad scan stays well inside its deadline.
    after = " " + "b" * 2000 + "\nthe next line"
    text = "a" * 200 + token + "b" * 2000 + after
    assert redact(text, ("credentials",), strict=strict) == \
        "a" * 200 + ph("github-pat") + after
    out = redact(text, GITLEAKS, strict=strict)
    assert out.endswith(after) and "b" * 9 not in out[:-len(after)]
    assert not _slices_left(token, out)


def test_a_long_value_is_replaced_to_the_end_of_its_run(engine_name):
    value = "ab01" * 400
    text = "api_key=" + value + '"'
    assert max(h.end for h in scan(text, ("broad",), strict=True)) < text.index('"')
    assert redact(text, ("broad",), strict=True) == "api_key=" + ph("generic-api-key") + '"'
    assert _whole_or_untouched(text, value, ("broad",), strict=False) == text


def test_a_value_at_the_end_of_the_text_is_replaced_whole(engine_name):
    body = corpus.chars(corpus.rng(72), 36)
    extra = corpus.chars(corpus.rng(73), 8)
    text = "ghp_" + body + extra
    for strict in (False, True):
        assert redact(text, ("credentials",), strict=strict) == ph("github-pat")
        assert [(h.start, h.end) for h in scan(text, ("credentials",), strict=strict)] == [
            (0, 40)]


@pytest.mark.parametrize("suffix", [', next', "] next", '" next', " next words", "'; end"])
def test_a_run_stops_before_a_word_a_quote_a_bracket_or_a_comma(engine_name, suffix):
    value = "ab01" * 80
    text = "api_key=" + value + suffix
    assert redact(text, ("broad",), strict=True) == \
        "api_key=" + ph("generic-api-key") + suffix
    kept = redact('api_key="' + corpus.chars(corpus.rng(74), 24) + '", next (item)',
                  ("broad",))
    assert kept.endswith('", next (item)')


@pytest.mark.parametrize("form", ["plain", "escaped once"])
def test_a_long_value_before_an_escaped_quote_keeps_the_quote(engine_name, form):
    value = "ab01" * 80
    plain = '{"api_key":"' + value + '"}'
    text = plain if form == "plain" else json_escaped(plain)
    out = redact(text, ("broad",), strict=True)
    assert out == text.replace(value, ph("generic-api-key"))
    assert _whole_or_untouched(text, value, ("broad",), strict=False)


def test_seeded_long_values_leave_no_tail(engine_name):
    r = corpus.rng(75)
    alphabet = corpus.ALNUM + "+/"
    for strict in (False, True):
        for _ in range(50):
            value = corpus.chars(r, 1600, alphabet)
            _whole_or_untouched("api_key=" + value + "\n", value, ("broad",), strict=strict)


def test_seeded_short_auth_values_leave_no_tail(engine_name):
    r = corpus.rng(76)
    alphabet = corpus.ALNUM + "+/"
    for strict in (False, True):
        for _ in range(50):
            value = corpus.chars(r, 32, alphabet)
            _whole_or_untouched("_auth=" + value, value, ("broad",), strict=strict)


@pytest.mark.parametrize("text", [
    "See the note, then close the [bracket].",
    'api_key = "hello", next',
    "a word, then (more) [left].",
    "",
])
@pytest.mark.parametrize("strict", [False, True])
def test_ordinary_text_comes_out_unchanged(engine_name, text, strict):
    assert redact(text, ("credentials", "broad"), strict=strict) == text


def test_every_set_replaces_a_run_to_its_end(engine_name, names_config):
    names_config()
    body = corpus.chars(corpus.rng(77), 36)
    extra = corpus.chars(corpus.rng(78), 10)
    text = "ghp_" + body + extra + "\n"
    for strict in (False, True):
        # With broad on, the longer high-entropy span keeps the label. Either way the
        # characters after the github rule's own match are inside the placeholder.
        out = redact(text, SETS, strict=strict)
        assert scan_mod._PLACEHOLDER.fullmatch(out[:-1]) and out.endswith("\n")
        assert not _slices_left(body, out) and not _slices_left(extra, out)
        assert [(h.rule, h.end) for h in scan(text, ("credentials",), strict=strict)] == [
            ("github-pat", 40)]


def test_a_stripe_value_is_replaced_to_the_end_of_its_run(engine_name):
    value = "sk_live_" + corpus.chars(corpus.rng(79), 120)
    text = value + " end"
    hits = scan(text, ("credentials",), strict=True)
    assert [(h.rule, h.start) for h in hits] == [("stripe-access-token", 0)]
    assert hits[0].end < len(value)
    assert redact(text, ("credentials",), strict=True) == ph("stripe-access-token") + " end"
    assert _whole_or_untouched(text, value, ("credentials",), strict=False) == text


def test_chat_redact_replaces_a_run_to_its_end(engine_name):
    value = "ab01" * 80
    text = "api_key=" + value
    assert chat_redact(text) == "api_key=" + ph("generic-api-key")


def test_value_characters_come_from_the_rules_token_classes():
    rules = scan_mod.load_sets()

    def chars(set_name, rule_id):
        return rules.by_id[(set_name, rule_id)].value_chars

    stops = set(" \t\n\r\"'`[](){}<>,;\\")
    generic = chars("broad", "generic-api-key")
    assert set("+/.=_") <= generic
    assert generic.isdisjoint(stops)
    assert chars("credentials", "stripe-access-token") == set(string.ascii_letters + string.digits)
    assert chars("credentials", "github-pat") == set(string.ascii_letters + string.digits)
    assert chars("broad", "credential-assignment") == frozenset()
    entropy = chars("broad", "high-entropy-run")
    assert "+" in entropy and "/" not in entropy and "." not in entropy
    slash = chars("broad", "high-entropy-slash-run")
    assert "/" in slash and "+" in slash and "_" not in slash
    curl = chars("credentials", "curl-auth-header")
    assert curl and "+" in curl and curl.isdisjoint(stops)
    # An escaped hyphen in a class is a literal, so the run includes it.
    duffel = chars("credentials", "duffel-api-token")
    assert set("-_=") <= duffel and duffel.isdisjoint(stops)
    assert "-" in scan_mod._expand_class(r"a-z0-9\-=_")
    for rule in rules.by_id.values():
        assert rule.value_chars.isdisjoint(stops), rule.id


def test_redact_version():
    assert REDACT_VERSION == 4
    assert "REDACT_VERSION" in moxi_secrets.__all__


def test_seen_through_is_the_api_modules():
    assert moxi_secrets.seen_through is scan_mod.seen_through
    assert "seen_through" in moxi_secrets.__all__

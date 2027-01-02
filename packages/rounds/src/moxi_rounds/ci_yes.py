"""The yes a person gives Moxi to push a project's builds to its repo on GitHub: one entry,
`KEY=OWNER/NAME:VISIBILITY@LOGIN`, the project's key in any case, its repo on github.com,
whether that repo is `public`, `private` or `internal`, and the GitHub account Moxi acts
as. The repo, its visibility and the account stand in the value itself, so a yes given to
one of them is never a yes to another.

**Reading an entry** (`parse`): a key alone, or an entry any part of which is missing or
not of its shape, is refused with `BadEntry`, whose words say what is wrong and name the
look (`moxi rounds ci KEY`), which prints the entry whole.

**Whether the yes still holds** (`read`), asked before every write to GitHub. It reads
again, each time:

- `origin`'s fetch address and every push address of it, as git gives them with its
  `insteadOf` and `pushInsteadOf` rewrites applied, each naming the entry's repo on
  github.com;
- GitHub's own name and visibility for that repo, and that the account may push there;
- the login `gh` acts as on github.com.

It answers one of three, and keeps them apart: `Holds`; `Ended`, when any of these differs
from the entry, with every difference it found in words (`Ended.differences`); and
`Unread`, when a read failed and nothing differed, so it is not known. An ended yes lets
nothing be written until the person has said yes to a new entry. A read that failed is
not a difference: it stops the write too, and is tried again. A repo GitHub answers it
has not got (404) is a difference, since that is an answer; every other refusal, no
network, gh missing, not signed in or a locked keyring is a failed read.

Addresses compare as GitHub compares names, in any letter case; GitHub's own name for the
repo and the account's login must be the entry's letter for letter, since a renamed repo
or another account is not the one the yes named. This module only reads.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import ci, ci_github, ci_look, gh_auth, gitreads

#: The visibilities an entry may name, as GitHub names them.
VISIBILITIES = ("internal", "private", "public")
#: The command that prints a project's entry whole.
LOOK = "moxi rounds ci {key}"

_ENTRY = re.compile(
    r"^(?P<key>[^\s=]+)=(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)"
    r"/(?P<name>[A-Za-z0-9._-]+):(?P<visibility>[a-z]+)"
    r"@(?P<login>[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)$")
_SHAPE = "KEY=OWNER/NAME:VISIBILITY@LOGIN"


class BadEntry(ValueError):
    """An entry that is not a whole yes: `text` as given, `why` in words."""

    def __init__(self, text: str, why: str):
        self.text = text
        self.why = why
        super().__init__(why)


@dataclass(frozen=True)
class Entry:
    """One yes: the project's `key` as written, the repo `owner` and `name` on
    github.com, its `visibility`, and the `login` Moxi acts as."""

    key: str
    owner: str
    name: str
    visibility: str
    login: str

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def url(self) -> str:
        """The one address a push under this yes goes to."""
        return f"https://{ci_github.HOST}/{self.slug}.git"

    def text(self) -> str:
        """The entry as a person writes it."""
        return f"{self.key}={self.slug}:{self.visibility}@{self.login}"

    def is_for(self, key: str) -> bool:
        """Whether the entry is the one of the project `key`, in any letter case."""
        return self.key.casefold() == key.casefold()


def parse(text: str) -> Entry:
    """The entry `text`. Raises `BadEntry` for a key alone and for any other text that
    is not of the shape `KEY=OWNER/NAME:VISIBILITY@LOGIN`."""
    text = text.strip()
    key = text.partition("=")[0] or text
    look = LOOK.format(key=key or "KEY")
    if not text:
        raise BadEntry(text, f"an entry is {_SHAPE}, and this one is empty")
    if "=" not in text:
        raise BadEntry(text, f"{text} is a key alone, and an entry names the repo, its "
                             f"visibility and the account too: {look} prints it whole")
    match = _ENTRY.match(text)
    if match is None or match["name"] in (".", ".."):
        raise BadEntry(text, f"{text} is not an entry of the shape {_SHAPE}: {look} "
                             "prints it whole")
    if match["visibility"] not in VISIBILITIES:
        raise BadEntry(text, f"{text} names the visibility {match['visibility']}, and it "
                             f"is one of {', '.join(VISIBILITIES)}: {look} prints it whole")
    return Entry(match["key"], match["owner"], match["name"].removesuffix(".git"),
                 match["visibility"], match["login"])


# -- whether the yes holds ---------------------------------------------------------------

@dataclass(frozen=True)
class Holds:
    """The yes holds: everything read names what the entry names."""

    entry: Entry

    def words(self) -> str:
        return (f"The yes for {self.entry.key} holds: github.com/{self.entry.slug} "
                f"({self.entry.visibility}), as {self.entry.login}.")


@dataclass(frozen=True)
class Ended:
    """The yes has ended: each of `differences` is one thing read that differs from the
    entry, in words."""

    entry: Entry
    differences: tuple[str, ...]

    def words(self) -> str:
        return (f"The yes for {self.entry.key} has ended: "
                f"{'; '.join(self.differences)}. Moxi writes nothing to GitHub until you "
                f"say yes again: {LOOK.format(key=self.entry.key)} prints the entry to "
                f"put in the place of {self.entry.text()}.")


@dataclass(frozen=True)
class Unread:
    """Whether the yes holds is not known: each of `failures` is a read that failed."""

    entry: Entry
    failures: tuple[str, ...]

    def words(self) -> str:
        return (f"Moxi couldn't read whether the yes for {self.entry.key} still holds: "
                f"{'; '.join(self.failures)}. Nothing was written, and it is tried again.")


Answer = Holds | Ended | Unread

#: How long each git read may take.
GIT_TIMEOUT_S = 30.0


def _names_repo(url: str, entry: Entry) -> bool:
    place = ci_look.place_of(url)
    return (place is not None and place.host == ci_github.HOST and place.slug is not None
            and place.slug.casefold() == entry.slug.casefold())


def _addresses(root: Path, entry: Entry, differences: list[str],
               failures: list[str]) -> None:
    """Read origin's fetch address and each push address, each against the entry."""
    git = gitreads.Git(root)
    for what, args in (("fetch", ("remote", "get-url", "origin")),
                       ("push", ("remote", "get-url", "--push", "--all", "origin"))):
        answer = git.answer(*args, timeout_s=GIT_TIMEOUT_S)
        if answer.code == 2:
            differences.append("the project has no remote named origin")
            return
        if not answer.ok:
            failures.append(f"git remote get-url {gitreads.failure(answer)}")
            continue
        urls = [line.strip() for line in answer.out.decode("utf-8", "replace").splitlines()
                if line.strip()]
        if not urls:
            failures.append(f"git gave no {what} address of origin")
        for url in urls:
            if not _names_repo(url, entry):
                differences.append(f"origin's {what} address is {url}, not "
                                   f"github.com/{entry.slug}")


def _github(entry: Entry, differences: list[str], failures: list[str], *, cwd) -> None:
    """Read GitHub's name and visibility of the repo, the push right and gh's account."""
    try:
        repo = ci_github.read_repo(entry.slug, cwd=cwd)
    except ci.ReadFailed as exc:
        refused = ci_github.refusal_of(exc)
        if refused is not None and refused.status == 404:
            differences.append(f"GitHub has no repo {entry.slug} the account can see")
        else:
            failures.append(f"GitHub's repo {entry.slug} couldn't be read: {exc.why}")
    else:
        if repo.slug != entry.slug:
            differences.append(f"GitHub names the repo {repo.slug}, not {entry.slug}")
        if repo.visibility != entry.visibility:
            differences.append(f"{entry.slug} is {repo.visibility} on GitHub, not "
                               f"{entry.visibility}")
        if repo.can_push is None:
            failures.append(f"GitHub didn't answer whether the account can push to {entry.slug}")
        elif not repo.can_push:
            differences.append(f"GitHub doesn't let the account push to {entry.slug}")
    try:
        login = ci_github.read_account(cwd=cwd)
    except ci.ReadFailed as exc:
        failures.append(f"gh's account on github.com couldn't be read: {exc.why}")
    else:
        if login != entry.login:
            differences.append(f"gh acts as {login} on github.com, not {entry.login}")


def read(entry: Entry, *, root: Path, cwd=None) -> Answer:
    """Whether the yes `entry` still holds for the repo at `root`: every part read again
    now. Writes nothing."""
    differences: list[str] = []
    failures: list[str] = []
    _addresses(Path(root), entry, differences, failures)
    with gh_auth.group():
        _github(entry, differences, failures, cwd=root if cwd is None else cwd)
    if differences:
        return Ended(entry, tuple(differences))
    if failures:
        return Unread(entry, tuple(failures))
    return Holds(entry)


__all__ = ["VISIBILITIES", "LOOK", "GIT_TIMEOUT_S", "BadEntry", "Entry", "parse", "Holds",
           "Ended", "Unread", "Answer", "read"]

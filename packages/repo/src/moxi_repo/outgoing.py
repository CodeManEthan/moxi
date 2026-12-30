"""Which commits a push sends: what the address it goes to lacks.

``outgoing(git, remote, updates)`` takes a pre-push git hook's ref updates and returns the
commits they send that the address doesn't have. What counts as there is what the address
lists as its branches and tags, asked at this push, and the old tips git was given for this
push (a ref update's ``remote_sha``, when that commit is held here). Every other commit
reachable from the pushed tips is in the answer. This clone's tracking refs only say when
fetching a listed branch's tip is worth it.

The steps:

1. The heads are the commits the updates' ``local_sha`` name (a tag peeled; what peels to
   no commit is dropped). The given tips are the updates' ``remote_sha`` held here as
   commits.
2. ``rest`` is every commit reachable from a head and from no given tip. When it is
   empty, nothing is asked, so a delete alone asks nothing.
3. The addresses: ``url`` alone when given; else each push address of the configured
   remote ``remote``. When ``url`` isn't given and ``remote`` is no configured remote, or
   is empty, nothing is asked and ``rest`` is the answer.
4. Each address is asked ``git ls-remote --heads --tags``; only its branches and tags
   count.
5. A listed tip held here leaves out what it reaches; one not held leaves out nothing.
   The check reads with ``--no-lazy-fetch`` (read again without it on a git that lacks it),
   so a partial clone fetches nothing for it.
6. A commit any address lacks stays in.
7. A branch the address lists whose tip isn't here, while ``refs/remotes/REMOTE/BRANCH``
   would leave commits out, is fetched from the address (objects only: no ref and no
   ``FETCH_HEAD`` changes), and steps 5 and 6 run again.

The address is asked as given: git hands a pre-push hook its push address with
``insteadOf`` and ``pushInsteadOf`` already applied, so when ``ls-remote`` would rewrite it
again a ``url.ADDRESS.insteadOf=ADDRESS`` rule keeps it. An address that still reads as
another can't be asked. A configured remote's ``proxy``, ``proxyAuthMethod`` and
``uploadpack`` go with each ask.

One budget, ``budget_s``, holds for the whole call. An ask that fails is asked again after
waits of 2, 10 and 30 s while the budget lasts, with one line on stderr before each wait;
one that ran out of time isn't. With ``url`` given, each ask and the fetch get what is left
of the budget as ``timeout_s``; without it the callable's own limit holds.

When an address gives no answer and every update that sends something moves on from a
given tip, the answer is ``rest`` from step 2 and ``unanswered`` says why. Otherwise
``Unanswered`` is raised: its text names the address and git's reason, and its ``fix`` is
the command that shows what git says.

``in_parts(commits, address)`` hands commits out 200 at a time and, for more than one
part, says how far it is on stderr.

Every git call ignores replacement refs, as the push does. No text holds an address's
userinfo (``shown_url``, ``redacted``). The git callable is
``git(*args, stdin_data=None, binary=True, timeout_s=...)``, returning a finished process
without raising for git's own exit status. Standard library only.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from moxi_repo.added import NO_REPLACE, ReadError

#: Seconds one ``outgoing`` call may spend asking addresses and fetching, over all tries.
ASK_BUDGET_S = 90.0
#: The waits, in seconds, before each further try of an ask that failed.
RETRY_WAITS_S = (2.0, 10.0, 30.0)
#: How many commits ``in_parts`` hands out at a time.
PART = 200
#: The fewest seconds between two lines of ``in_parts``' progress.
SAY_EVERY_S = 20.0
#: Above this many commits, ``in_parts``' first line says how to go on.
LONG_PUSH = 1000

#: Seams the tests replace: the clock and the wait.
_clock: Callable[[], float] = time.monotonic
_sleep: Callable[[float], None] = time.sleep

_HEADS = "refs/heads/"
_TAGS = "refs/tags/"

#: A URL's scheme and its userinfo, up to the last `@` before the path: git reads the
#: host after the last one, so a password may hold an unencoded `@`.
_USERINFO = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*://)[^/]*@")
#: A scheme and its userinfo anywhere in a line, up to an `@` with no `/` or space before
#: it: what `shown_url` drops, read inside text.
_USERINFO_IN = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/\s]*@")


def shown_url(url: str) -> str:
    """`url` without its userinfo (the `user:token@` after the scheme), as it is printed
    and logged: a remote URL can carry a credential."""
    return _USERINFO.sub(r"\1", url)


def redacted(text: str, urls) -> str:
    """`text` with no remote URL's secret, whichever program wrote it: each of `urls`'
    userinfo that holds one, as written and percent-decoded, is taken out wherever it
    stands (Git for Windows prints a file URL with a host as a local path,
    `//user:token@host/...`), with the `@` after it, and so is its password alone; any
    `scheme://userinfo@` left is cleaned as `shown_url` cleans a URL. A userinfo holds a
    secret when it has a password (`user:password`), or when it is an http(s) URL's alone,
    where a token stands as the user. A bare login name (ssh's `git`) is no secret: taking
    out every `git` would garble the line, so it is left in the text."""
    from urllib.parse import unquote

    for url in urls:
        for form in _secrets(url or ""):
            for spelled in dict.fromkeys((form, unquote(form))):
                text = text.replace(spelled + "@", "").replace(spelled, "")
    return _USERINFO_IN.sub(r"\1", text)


def _secrets(url: str) -> tuple[str, ...]:
    """The parts of `url`'s userinfo that are secret: the whole userinfo and its password
    for `user:password`; the userinfo of an http(s) URL with no password; else none."""
    found = _USERINFO.match(url)
    if not found:
        return ()
    info = found.group(0)[len(found.group(1)):-1]
    if ":" in info:
        password = info.split(":", 1)[1]
        return tuple(part for part in (info, password) if part)
    if found.group(1).lower() in ("http://", "https://") and info:
        return (info,)
    return ()


@dataclass(frozen=True)
class Outgoing:
    """The commits a push sends that its address lacks, in `rev-list` order, and why an
    address gave no answer when the push went on without one (else None)."""

    commits: tuple[str, ...]
    unanswered: str | None = None


class Unanswered(ReadError):
    """An address that can't say what it has, for a push that needs its answer. `address`
    is shown without userinfo, `reason` is git's, cleaned, and `fix` is the command that
    shows what git says."""

    def __init__(self, address: str, reason: str, fix: str):
        super().__init__(f"can't tell what {address} already has: {reason}")
        self.address, self.reason, self.fix = address, reason, fix


class _NoAnswer(Exception):
    def __init__(self, reason: str, fix: str):
        super().__init__(reason)
        self.reason, self.fix = reason, fix


def _zero(oid: str) -> bool:
    return not oid or not oid.strip("0")


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value or ""


class _Reader:
    """One call's git, clock and budget."""

    def __init__(self, git, remote: str, url: str | None, budget_s: float):
        self.git, self.remote, self.url = git, remote, url
        self.budget_s = budget_s
        self.ends = _clock() + budget_s

    def left(self) -> float:
        return self.ends - _clock()

    def run(self, *args: str, stdin_data: bytes | str | None = None, limited: bool = False):
        more = {"timeout_s": max(self.left(), 0.001)} if limited and self.url else {}
        return self.git(NO_REPLACE, *args, stdin_data=stdin_data, binary=True, **more)

    def checked(self, *args: str, stdin_data: bytes | str | None = None) -> str:
        done = self.run(*args, stdin_data=stdin_data)
        if done.returncode != 0:
            lines = [line.strip() for line in _text(done.stderr).splitlines() if line.strip()]
            raise ReadError(f"git {args[0]} failed: {lines[-1] if lines else done.returncode}")
        return _text(done.stdout)

    def held(self, ids: Iterable[str]) -> dict[str, str]:
        """Each of `ids` that peels to a commit held here -> that commit."""
        ids = sorted({str(i) for i in ids if not _zero(str(i))})
        if not ids:
            return {}
        data = "".join(f"{i}^{{commit}}\n" for i in ids)
        form = "--batch-check=%(objectname)"
        done = self.run("--no-lazy-fetch", "cat-file", form, stdin_data=data)
        if done.returncode != 0:
            # A git older than 2.45 doesn't know the option.
            out = self.checked("cat-file", form, stdin_data=data)
        else:
            out = _text(done.stdout)
        lines = out.splitlines()
        if len(lines) != len(ids):
            raise ReadError("git cat-file gave a line for each id it was not asked")
        return {i: line for i, line in zip(ids, lines) if line and " " not in line}

    def rest(self, heads: Iterable[str], tips: Iterable[str]) -> list[str]:
        lines = [*heads, *(f"^{t}" for t in sorted(set(tips)))]
        return self.checked("rev-list", "--stdin", stdin_data="\n".join(lines) + "\n").split()

    def count(self, heads: Iterable[str], tips: Iterable[str]) -> int:
        lines = [*heads, *(f"^{t}" for t in sorted(set(tips)))]
        return int(self.checked("rev-list", "--count", "--stdin",
                                stdin_data="\n".join(lines) + "\n").strip() or 0)

    def config(self, key: str) -> str | None:
        done = self.run("config", "--get", key)
        return _text(done.stdout).strip() if done.returncode == 0 else None

    def addresses(self) -> list[str] | None:
        """The addresses to ask, or None when there is none to ask."""
        if self.url:
            return [self.url]
        if not self.remote:
            return None
        done = self.run("remote", "get-url", "--push", "--all", self.remote)
        found = [line.strip() for line in _text(done.stdout).splitlines() if line.strip()]
        return found if done.returncode == 0 and found else None

    def options(self, address: str) -> tuple[list[str], list[str]]:
        """(git's own options, the command's) that ask `address` as given, with what the
        configured remote carries. Raises `_NoAnswer` when git would ask another place."""
        own: list[str] = []
        command: list[str] = []
        if self._configured():
            proxy = self.config(f"remote.{self.remote}.proxy")
            if proxy is not None:
                own += ["-c", f"http.proxy={proxy}"]
            method = self.config(f"remote.{self.remote}.proxyAuthMethod")
            if method is not None:
                own += ["-c", f"http.proxyAuthMethod={method}"]
            pack = self.config(f"remote.{self.remote}.uploadpack")
            if pack is not None:
                command.append(f"--upload-pack={pack}")
        if self._get_url(own, address) == address:
            return own, command
        if "=" not in address:
            keep = [*own, "-c", f"url.{address}.insteadOf={address}"]
            if self._get_url(keep, address) == address:
                return keep, command
        raise _NoAnswer("git's url rules would send the question to another address",
                        f"git ls-remote --get-url {_quote(shown_url(address))}")

    def _configured(self) -> bool:
        return bool(self.remote) and self.config(f"remote.{self.remote}.url") is not None

    def _get_url(self, own: list[str], address: str) -> str:
        return self.checked(*own, "ls-remote", "--get-url", "--", address).strip()

    def ask(self, address: str, own: list[str], command: list[str]) -> dict[str, str]:
        """The address's branches and tags, ref -> id. Raises `_NoAnswer`."""
        shown = shown_url(address)
        fix = f"git ls-remote {_quote(shown)}"
        waits = list(RETRY_WAITS_S)
        while True:
            if self.left() <= 0:
                raise _NoAnswer(f"no answer within {_seconds(self.budget_s)}", fix)
            try:
                done = self.run(*own, "ls-remote", "--heads", "--tags", *command, "--",
                                address, limited=True)
            except subprocess.TimeoutExpired:
                raise _NoAnswer(f"no answer within {_seconds(self.budget_s)}", fix) from None
            if done.returncode == 0:
                return _listing(_text(done.stdout))
            reason = _reason(_text(done.stderr), address) or f"git exited {done.returncode}"
            if not waits or waits[0] >= self.left():
                raise _NoAnswer(reason, fix)
            wait = waits.pop(0)
            sys.stderr.write(f"{shown} gave no answer; asking again in {int(wait)} s\n")
            sys.stderr.flush()
            _sleep(wait)

    def fetch(self, address: str, own: list[str], command: list[str],
              branches: list[str]) -> None:
        data = "".join(f"{_HEADS}{b}\n" for b in branches).encode("utf-8")
        fix = f"git fetch {_quote(shown_url(address))} {_quote(branches[0])}"
        if self.left() <= 0:
            raise _NoAnswer("no time was left to fetch what it lists", fix)
        try:
            done = self.run(*own, "fetch", "-q", "--no-tags", "--no-write-fetch-head",
                            "--no-recurse-submodules", "--no-auto-maintenance", *command,
                            "--stdin", address, stdin_data=data, limited=True)
        except subprocess.TimeoutExpired:
            raise _NoAnswer("the fetch of what it lists ran out of time", fix) from None
        if done.returncode != 0:
            reason = _reason(_text(done.stderr), address) or f"git exited {done.returncode}"
            raise _NoAnswer(f"what it lists could not be fetched: {reason}", fix)

    def tracking(self) -> dict[str, str]:
        """This clone's tracking refs of `remote`, branch -> id."""
        if not self.remote:
            return {}
        prefix = f"refs/remotes/{self.remote}/"
        done = self.run("for-each-ref", "--format=%(refname) %(objectname)", prefix)
        if done.returncode != 0:
            return {}
        out = {}
        for line in _text(done.stdout).splitlines():
            ref, _, oid = line.partition(" ")
            if ref.startswith(prefix) and ref != prefix + "HEAD":
                out[ref[len(prefix):]] = oid
        return out


def _quote(text: str) -> str:
    from moxi_repo.run import quote_arg

    return quote_arg(text)


def _seconds(value: float) -> str:
    return f"{max(int(value), 0)} s"


def _listing(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        oid, _, ref = line.partition("\t")
        if ref.startswith((_HEADS, _TAGS)):
            out[ref] = oid.strip()
    return out


def _reason(stderr: str, address: str) -> str:
    """git's first line that isn't blank, and the second when there is one, with no
    userinfo."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    return redacted("; ".join(lines[:2]), (address,))


def outgoing(git, remote: str, updates: Iterable, *, url: str | None = None,
             budget_s: float = ASK_BUDGET_S) -> Outgoing:
    """The commits `updates` send that the address lacks (see the module's text).

    `remote` is the name or address git handed the pre-push hook; `url`, when given, the
    one address to ask. `updates` are `PushUpdate`s; only `local_sha` and `remote_sha` are
    read. Raises `Unanswered`, or `ReadError` when a read here fails.
    """
    updates = list(updates)
    reader = _Reader(git, remote or "", url or None, budget_s)
    peeled = reader.held(str(u.local_sha) for u in updates)
    heads = list(dict.fromkeys(peeled[str(u.local_sha)] for u in updates
                               if str(u.local_sha) in peeled))
    given_by = reader.held(str(u.remote_sha) for u in updates)
    given = set(given_by.values())
    rest = reader.rest(heads, given) if heads else []
    if not rest:
        return Outgoing(())
    addresses = reader.addresses()
    if addresses is None:
        return Outgoing(tuple(rest))
    on_old_tips = all(str(u.remote_sha) in given_by for u in updates
                      if str(u.local_sha) in peeled)
    sent: set[str] = set()
    unanswered: list[str] = []
    for address in addresses:
        try:
            sent.update(_one(reader, address, heads, given, rest))
        except _NoAnswer as exc:
            shown = shown_url(address)
            if not on_old_tips:
                raise Unanswered(shown, exc.reason, exc.fix) from None
            unanswered.append(f"{shown} gave no answer: {exc.reason}")
            sent.update(rest)
    return Outgoing(tuple(c for c in rest if c in sent),
                    "; ".join(unanswered) if unanswered else None)


def _one(reader: _Reader, address: str, heads: list[str], given: set[str],
         rest: list[str]) -> list[str]:
    """What `address` lacks of `rest`. Raises `_NoAnswer`."""
    own, command = reader.options(address)
    listed = reader.ask(address, own, command)
    held = reader.held(listed.values())
    have = set(held.values())
    left = reader.rest(heads, given | have)
    if not left:
        return left
    tracking = reader.tracking()
    want = []
    for ref, oid in sorted(listed.items()):
        branch = ref[len(_HEADS):] if ref.startswith(_HEADS) else None
        # A branch with no tracking ref here says nothing about whether to fetch.
        if branch is None or branch not in tracking or oid in held:
            continue
        if reader.count(heads, given | have | {tracking[branch]}) < len(left):
            want.append(branch)
    if not want:
        return left
    reader.fetch(address, own, command, want)
    have = set(reader.held(listed.values()).values())
    return reader.rest(heads, given | have)


def in_parts(commits: Iterable[str], address: str, *,
             say: Callable[[str], None] | None = None) -> Iterator[tuple[str, ...]]:
    """`commits` 200 at a time. For more than one part it says, through `say` (stderr,
    flushed, when None), how many it checks for `address` and, after a part and at most
    once in 20 s, how far it is. No line names a commit or a file."""
    commits = tuple(commits)
    total = len(commits)
    if say is None:
        def say(line: str) -> None:
            sys.stderr.write(line + "\n")
            sys.stderr.flush()
    many = total > PART
    if many:
        first = f"checking {total:,} commits for {shown_url(address)}"
        if total > LONG_PUSH:
            first += ("; this can take minutes. If the host closes the connection "
                      "meanwhile, push an older commit first (git push NAME "
                      "COMMIT:refs/heads/BRANCH), then the rest")
        say(first)
    last = _clock()
    for at in range(0, total, PART):
        yield commits[at:at + PART]
        done = min(at + PART, total)
        if many and done < total and _clock() - last >= SAY_EVERY_S:
            say(f"checked {done:,} of {total:,} commits")
            last = _clock()


__all__ = ["ASK_BUDGET_S", "Outgoing", "Unanswered", "in_parts", "outgoing", "redacted",
           "shown_url"]

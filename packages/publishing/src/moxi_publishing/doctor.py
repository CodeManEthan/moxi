"""publishing's doctor rows: `rows()`, which the announcement's `DOCTOR` names.

Read-only, and no row uses the network. For each repo repo has indexed:

- `fail` when the repo carries the public flag and one of the three pieces is missing or
  disabled there, since part of what the flag promises then doesn't run;
- `fail` when a publishing piece is registered in a repo without its flag (the message
  and content pieces need the clean or public flag, the push piece the public one): it
  refuses every commit or push there;
- for a repo that keeps clean history and isn't public: `fail` when the message or
  content piece is missing or disabled, and the interpreter and later-hook rows below for
  those two pieces, whose fixes keep the repo private; else one `ok` row;
- `fail` when a hook command repo wrote for a piece's event names another interpreter
  than `moxi-publishing.interpreter`, the one `enable` registered the pieces with;
- `fail` when a commit-msg hook of the repo's own runs after the pieces while the message
  piece's `drop-trailer` names `Commit-Check` or holds no value (which reads as the seed,
  which names it): that hook would never see the line it checks;
- `warn` when the repo's `user.email` (or `user.name`, when secrets' author has no email)
  isn't secrets' `author.*`, since the push piece then reads none of the repo's commits as
  its own and refuses no leftover drop or pass key;
- `warn` when `moxi-publishing.github` is unset, when `publishing.yml`, the public scan
  GitHub runs on every push, is missing, and when a workflow file `moxi publishing
  workflows write` writes is there but differs from its template;
- `fail` when the push piece still holds the retired `word-required` as true (it then
  refuses every push), and `warn` when it holds it with any other value, naming the
  commands that move it to push approval and remove it;
- for a repo whose push piece sets `standing-branch`: `fail` when a pattern is bad (the
  piece then refuses every push) or `moxi-publishing.github` is unset (no push of `main`
  then waits for CI on a standing branch), and `warn` when no push URL of the remote
  `origin` reduces, by the push piece's rule (`push.github_repo`), to
  `moxi-publishing.github`, naming each URL. The URLs are git's own (`git remote get-url
  --push --all origin`): `pushurl` where set, else `url`, each after `insteadOf` and
  `pushInsteadOf` rewriting, as git hands them to the pre-push hook. A repo with no
  `origin`, or an `origin` with no URL, warns too, since a push of `main` to `origin`
  then waits for no CI;
- `ok`, one row, for a flagged repo with none of the above `fail`s, naming the standing
  patterns where there are some.
- `ok`, one row more, for a public repo whose push piece is enabled and which has no
  record of a passing whole-tree scan, or a branch's record that differs from secrets'
  private names (`push.scan_owed`, which reads only branches the repo still has): a full
  scan is owed at the next push, which a hit there refuses.
- `ok`, one row more, for a repo left out of project add (`moxi-publishing.left-out`),
  saying a project add turns neither clean history nor push approval on there.

Then, once: `warn` when secrets' private names list is empty or can't be read, and when
the push log can't be written, since the push piece then refuses every push.
With no flagged repo and no stray piece, one `ok` row says so.

A repo's flags are its own: the clean flag `moxi publishing clean-history enable` writes,
or the public flag, which counts as clean too.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

from moxi.doctor import Row
from moxi.terminal import pasted_line

MODULE = "publishing"
#: The trailer a commit-msg hook running after the pieces may check; dropped, it is gone
#: before that hook reads the message.
CHECKED_TRAILER = "Commit-Check"
DROP_KEY = "drop-trailer"
PASS_KEY = "pass-trailer"
#: The events of the three pieces, and of the two clean history registers.
EVENTS = ("commit-msg", "pre-commit", "pre-push")
CLEAN_EVENTS = ("commit-msg", "pre-commit")


def rows() -> Iterator[Row]:
    from moxi_repo import api

    try:
        repos = api.indexed_repos()
    except api.Failure as exc:
        yield Row(MODULE, "repos", "fail", f"repo's index can't be read: {exc.text}",
                  problem="Publishing cannot read repo's list of repos, so it checks none "
                          "of them",
                  fix_words="See why in repo's own rows of the doctor")
        return
    seen = False
    for _key, _entry, repo, _why in repos:
        if repo is None:
            continue
        found = list(_repo_rows(str(repo.root)))
        if found:
            seen = True
            yield from found
        yield from _left_out_rows(str(repo.root))
    if not seen:
        yield Row(MODULE, "repos", "ok", "no repo keeps a clean history or is marked "
                                         "public")
        return
    yield from _once_rows()


def _repo_rows(root: str) -> Iterator[Row]:
    from moxi_publishing import flag

    name = f"repo {root}"
    try:
        public = flag.is_public(root)
        clean = flag.is_clean(root)
        # The approval piece reads no flag, so it never makes a repo's row here.
        have = {piece: state for piece, state in flag.registered(root).items()
                if piece in flag.PIECES}
    except flag.Failure as exc:
        yield Row(MODULE, name, "fail", exc.text,
                  problem="Publishing cannot read this repo's git config, so it cannot tell "
                          "which guards run here",
                  fix_words="Check that git runs here and can read the repo's config, as "
                            "the detail says")
        return
    if not clean and not have:
        return
    if not clean:
        yield _unflagged_row(root, name, have)
        return
    if not public:
        yield from _clean_rows(root, name, have)
        return
    missing = [piece for piece in flag.PIECES if piece not in have]
    off = [piece for piece in flag.PIECES if piece in have and not have[piece]["enabled"]]
    if missing or off:
        parts = ([f"missing: {', '.join(missing)}"] if missing else []) + (
            [f"disabled: {', '.join(off)}"] if off else [])
        yield Row(MODULE, name, "fail",
                  f"marked public, but not every guard runs ({'; '.join(parts)})",
                  problem=_guards_problem("The repo is marked public", missing, off),
                  **_guards_fix(root, ["moxi", "publishing", "enable", root],
                                "Enable publishing again", missing, off))
        return
    problems = list(_leftover_rows(root, name, have)) + list(
        _interpreter_rows(root, name)) + list(
        _later_hook_rows(root, name, have)) + list(_warn_rows(root, name)) + list(
        _standing_rows(root, name, have))
    yield from problems
    if not any(row.state == "fail" for row in problems):
        patterns = _standing_values(have)
        yield Row(MODULE, name, "ok", "marked public; the three pieces are enabled" + (
            f"; standing branches: {' '.join(patterns)}" if patterns else ""))
    yield from _scan_owed_rows(root)


def _unflagged_row(root: str, name: str, have: dict) -> Row:
    """The row of pieces registered in a repo marked neither clean nor public. The push
    piece needs the public flag, the other two either flag."""
    from moxi_publishing import flag

    refused = " and ".join(what for what, pieces in (
        ("commit", (flag.MESSAGE, flag.CONTENT)), ("push", (flag.PUSH,)))
        if any(piece in have for piece in pieces))
    disable = pasted_line(["moxi", "publishing", "disable", root])
    if flag.PUSH in have:
        words = ("Mark the repo public, which the push piece needs, or remove "
                 f"publishing's pieces and the guards they keep with {disable}")
        command = ["moxi", "publishing", "enable", root]
    else:
        public = pasted_line(["moxi", "publishing", "enable", root])
        words = ("Keep a clean history here, which the pieces need, or mark the repo "
                 f"public with {public}, or remove publishing's pieces and the guards they "
                 f"keep with {disable}")
        command = ["moxi", "publishing", "clean-history", "enable", root]
    return Row(MODULE, name, "fail",
               f"{', '.join(sorted(have))} registered, but the repo is marked neither "
               "clean nor public, so each refuses",
               problem="The repo is marked neither clean nor public, so publishing's git "
                       f"hook pieces here refuse every {refused}",
               fix_words=words, fix_command=command)


def _guards_problem(marked: str, missing: list, off: list) -> str:
    """The sentence of a flagged repo whose pieces don't all run: `marked` says how the
    repo is marked, and the rest names the missing pieces, the switched-off ones, or
    both."""
    if missing and off:
        return f"{marked}, but some of its git hook pieces are missing or switched off"
    if missing:
        return (f"{marked}, but a git hook piece it needs is missing" if len(missing) == 1
                else f"{marked}, but some git hook pieces it needs are missing")
    return (f"{marked}, but a git hook piece it needs is switched off" if len(off) == 1
            else f"{marked}, but some git hook pieces it needs are switched off")


def _guards_fix(root: str, enable: list, again: str, missing: list, off: list) -> dict:
    """The fix of a flagged repo whose pieces don't all run: `enable`, which registers the
    missing pieces and which `again` says in words, else repo's `git-hooks enable` of the
    first piece switched off."""
    if missing:
        words = f"{again}, which registers the missing pieces"
        if off:
            words += (", then turn each piece still switched off back on with "
                      + pasted_line(["moxi", "repo", "git-hooks", "enable", root, "PIECE"]))
        return {"fix_words": words, "fix_command": enable}
    return {"fix_words": "Turn that piece back on" if len(off) == 1 else
            "Turn the first piece back on, then each other one the detail names the same "
            "way",
            "fix_command": ["moxi", "repo", "git-hooks", "enable", root, off[0]]}


def _scan_owed_rows(root: str) -> Iterator[Row]:
    """The row saying the next push scans whole trees; none when it doesn't, or when that
    can't be told (the private names row below says why)."""
    from moxi_repo.api import quote_arg

    from moxi_publishing import push

    if push.scan_owed(root):
        yield Row(MODULE, f"repo {root} full scan", "ok",
                  "full scan owed at the next push: the private names changed since a "
                  "branch's last whole-tree scan passed here, or none has run yet, and a "
                  "hit in any file refuses that push; moxi publishing scan "
                  f"{quote_arg(root)} shows any hit now")


def _left_out_rows(root: str) -> Iterator[Row]:
    """The row of a repo left out of project add; none for any other, or one whose git
    config can't be read (its own rows say so)."""
    from moxi_publishing import flag

    try:
        left_out = flag.is_left_out(root)
    except flag.Failure:
        return
    if left_out:
        yield Row(MODULE, f"repo {root} project add", "ok",
                  f"left out of project add ({flag.LEFT_OUT}): a project add turns neither "
                  "clean history nor push approval on here")


def _clean_rows(root: str, name: str, have: dict) -> Iterator[Row]:
    """The rows of a repo that keeps clean history and isn't public."""
    from moxi_publishing import clean, flag

    if flag.PUSH in have:
        public = pasted_line(["moxi", "publishing", "enable", root])
        yield Row(MODULE, name, "fail",
                  f"{flag.PUSH} is registered, but the repo isn't marked public, so it "
                  "refuses every push",
                  problem="The push piece is registered, but the repo is not marked public, "
                          "so it refuses every push",
                  fix_words="Remove the push piece and the guard it keeps, which only a "
                            f"public repo uses, or mark the repo public with {public}",
                  fix_command=["moxi", "repo", "git-hooks", "remove", root, flag.PUSH])
    missing = [piece for piece in clean.PIECES if piece not in have]
    off = [piece for piece in clean.PIECES if piece in have and not have[piece]["enabled"]]
    if missing or off:
        parts = ([f"missing: {', '.join(missing)}"] if missing else []) + (
            [f"disabled: {', '.join(off)}"] if off else [])
        yield Row(MODULE, name, "fail",
                  f"keeps a clean history, but not every guard runs ({'; '.join(parts)})",
                  problem=_guards_problem("The repo keeps a clean history", missing, off),
                  **_guards_fix(root, ["moxi", "publishing", "clean-history", "enable",
                                       root], "Turn clean history on again", missing, off))
        return
    problems = list(_interpreter_rows(root, name, public=False)) + list(
        _later_hook_rows(root, name, have, public=False))
    yield from problems
    if not any(row.state == "fail" for row in problems) and flag.PUSH not in have:
        yield Row(MODULE, name, "ok",
                  "keeps a clean history; the message and content pieces are enabled")


def _leftover_rows(root: str, name: str, have: dict) -> Iterator[Row]:
    """The row for a push piece that still holds the retired `word-required`."""
    from moxi_publishing import flag, push

    values = [v.strip() for v in have[flag.PUSH]["settings"].get(push.WORD_REQUIRED, [])
              if v.strip()]
    if not values:
        return
    remove = ["moxi", "publishing", "enable", root, "--set", f"{push.WORD_REQUIRED}="]
    if push._true(values[-1]):
        # Removed alone, the setting would stop asking for the word before push approval
        # asks for it: the two steps go in the words, with no command.
        approval = pasted_line(["moxi", "publishing", "approval", "enable", root,
                                "--branch", "PATTERN"])
        yield Row(MODULE, name, "fail",
                  f"the push piece still holds {push.WORD_REQUIRED} = true, which is "
                  "retired, so it refuses every push; the word is push approval's now",
                  problem="The push piece still holds a retired setting that makes it "
                          "refuse every push",
                  fix_words="Ask for the word through push approval on each branch that "
                            f"needs it with {approval}, then remove the retired setting "
                            f"with {pasted_line(remove)}")
        return
    yield Row(MODULE, name, "warn",
              f"the push piece still holds the retired {push.WORD_REQUIRED} "
              f"({values[-1]}), which nothing reads",
              problem="The push piece still holds a retired setting that nothing reads",
              fix_words="Remove the retired setting", fix_command=remove)


def _standing_values(have: dict) -> list[str]:
    from moxi_publishing import flag, push

    values = have[flag.PUSH]["settings"].get(push.STANDING_BRANCH, [])
    return list(dict.fromkeys(v.strip() for v in values if v.strip()))


def _standing_rows(root: str, name: str, have: dict) -> Iterator[Row]:
    """The rows for a push piece that sets `standing-branch`; none when it sets none."""
    from moxi_publishing import flag, push

    if not _standing_values(have):
        return
    standing = push.Standing(have[flag.PUSH]["settings"])
    enable = ["moxi", "publishing", "enable", root]
    if standing.problems:
        example = pasted_line([*enable, "--set", f"{push.STANDING_BRANCH}=ci/*"])
        remove = pasted_line([*enable, "--set", f"{push.STANDING_BRANCH}="])
        yield Row(MODULE, name, "fail",
                  f"{'; '.join(standing.problems)}, so the push piece refuses every push",
                  problem=("A standing branch pattern is not valid, so the push piece "
                           "refuses every push" if len(standing.problems) == 1 else
                           "Some standing branch patterns are not valid, so the push piece "
                           "refuses every push"),
                  fix_words="Set the patterns again, each a fixed prefix the detail allows, "
                            f"as {example} does for one, which replaces the list; or remove "
                            "the setting, which stops pushes of main from waiting for CI, "
                            f"with {remove}")
        return
    github = flag.config_get(root, flag.GITHUB)
    names = " ".join(standing.patterns)
    if not github:
        yield Row(MODULE, name, "fail",
                  f"{push.STANDING_BRANCH} is {names}, but {flag.GITHUB} is unset, so no "
                  "push of main waits for CI on a standing branch",
                  problem="Standing branches are set, but not the repo's GitHub name, so no "
                          "push of main waits for CI",
                  fix_words=_github_words(root))
        return
    done = flag._git(root, "remote", "get-url", "--push", "--all", "origin")
    urls = [u for u in done.stdout.splitlines() if u] if done.returncode == 0 else []
    if not urls:
        yield Row(MODULE, name, "warn",
                  "the repo has no remote origin with a URL, so no push of main there "
                  f"waits for CI on {names}",
                  problem="The repo has no origin remote, so no push of main waits for CI "
                          "on a standing branch",
                  fix_words="Add the GitHub repo publishing names as the origin remote",
                  fix_command=["git", "-C", root, "remote", "add", "origin",
                               f"git@github.com:{github}.git"])
        return
    if not any(push.github_repo(url) == github for url in urls):
        from moxi_repo.api import shown_url

        shown = ", ".join(shown_url(url) for url in urls)
        yield Row(MODULE, name, "warn",
                  f"no push URL of origin ({shown}) reduces to {github} ({flag.GITHUB}) "
                  "in one of the three forms git sends to GitHub, so a push of main "
                  f"there waits for no CI on {names}",
                  problem="Origin does not push to the repo's GitHub repo, so no push of main "
                          "waits for CI on a standing branch",
                  fix_words="Point origin's push URL at the GitHub repo publishing names",
                  fix_command=["git", "-C", root, "remote", "set-url", "--push", "origin",
                               f"git@github.com:{github}.git"])


def _status(root: str) -> dict:
    from moxi_repo import api

    try:
        found = api.status(root)
    except api.Failure:
        return {}
    return found[0] if found else {}


def hook_commands(status: dict) -> dict[str, str | None]:
    """{event: the text git runs for it, as repo's status gives it} for the pieces'
    events; None when it can't be read."""
    events = status.get("events", {})
    return {event: (events.get(event) or {}).get("command") for event in EVENTS}


def _interpreter_rows(root: str, name: str, *, public: bool = True) -> Iterator[Row]:
    from moxi_publishing import flag

    recorded = flag.config_get(root, flag.INTERPRETER)
    fix = (["moxi", "publishing", "enable", root] if public
           else ["moxi", "publishing", "clean-history", "enable", root])
    again = "Enable publishing again" if public else "Turn clean history on again"
    if not recorded:
        yield Row(MODULE, name, "fail", f"{flag.INTERPRETER} is unset, so the interpreter "
                                        "the pieces run with can't be checked",
                  problem="Publishing has no record of the Python its pieces run with, so "
                          "it cannot check them",
                  fix_words=f"{again}, which records it", fix_command=fix)
        return
    # repo writes the interpreter into every hook command as one single-quoted sh word
    # with forward slashes.
    word = "'" + recorded.replace("\\", "/").replace("'", "'\\''") + "'"
    events = EVENTS if public else CLEAN_EVENTS
    wrong = [event for event, text in hook_commands(_status(root)).items()
             if event in events and (text is None or word not in text)]
    if wrong:
        # The refresh is right only from the recorded Python's environment, which a pasted
        # line can't carry, so the command is the other way: take this Python.
        refresh = pasted_line(["moxi", "repo", "git-hooks", "refresh", root])
        yield Row(MODULE, name, "fail",
                  f"the {', '.join(wrong)} hook command{'s' if len(wrong) > 1 else ''} "
                  f"{'do' if len(wrong) > 1 else 'does'} not run {recorded}, the "
                  f"interpreter {flag.INTERPRETER} records",
                  problem=("A git hook command does not run the Python publishing recorded "
                           "for its pieces" if len(wrong) == 1 else
                           "Some git hook commands do not run the Python publishing "
                           "recorded for its pieces"),
                  fix_words=f"{again} to take the Python Moxi runs with now, or keep the "
                            f"recorded one by running {refresh} from its environment",
                  fix_command=fix)


def drops_checked_trailer(values) -> bool:
    """Whether a `drop-trailer` setting names the checked trailer, reading a key that
    holds no value, or only empty ones, as the seed, which names it."""
    named = [v.strip() for v in values or [] if v.strip()]
    return not named or any(v.casefold() == CHECKED_TRAILER.casefold() for v in named)


def _later_hook_rows(root: str, name: str, have: dict, *,
                     public: bool = True) -> Iterator[Row]:
    from moxi_publishing import flag

    later = (_status(root).get("events", {}).get("commit-msg") or {}).get("existing")
    settings = have[flag.MESSAGE]["settings"]
    values = settings.get(DROP_KEY, [])
    if later and drops_checked_trailer(values):
        yield Row(MODULE, name, "fail",
                  f"a commit-msg hook runs after the pieces ({later}), and {DROP_KEY} "
                  + (f"names {CHECKED_TRAILER}" if values and any(v.strip() for v in values)
                     else f"holds no value, which reads as the seed naming {CHECKED_TRAILER}")
                  + ", so that hook never sees the line if it checks it",
                  problem="A commit-msg hook of the repo's own runs after the pieces, which "
                          f"drop the {CHECKED_TRAILER} line it may check",
                  **_later_hook_fix(root, values, settings.get(PASS_KEY, []),
                                    public=public))


def _others(values) -> list[str]:
    """The keys of `values` but the checked trailer, empty ones left out."""
    return [v.strip() for v in values if v.strip()
            and v.strip().casefold() != CHECKED_TRAILER.casefold()]


def _drops_kept(drop) -> list[str]:
    """The drop keys the later-hook fix keeps: the repo's own but the checked trailer, or
    the seed's when it has none; none when the seed has none either."""
    from moxi.config import ConfigError

    from moxi_publishing import settings as config

    keep = _others(drop)
    if keep:
        return keep
    try:
        return _others(config.load()[config.DROP_TRAILERS])
    except ConfigError:  # an unreadable config only loses the suggestion
        return []


def later_hook_command(root: str, drop, passed, *, public: bool = True) -> list[str]:
    """An `enable` that leaves a drop list the later-hook row passes, as a list of words:
    the repo's other drop keys, or the seed's when it has none, since a list left empty
    reads as the seed again; and the repo's pass keys with the checked trailer added,
    since `--set` replaces a whole list. For a repo that isn't public it is repo's
    `git-hooks add` of the message piece, which sets the same keys without marking the
    repo public. With no other drop key anywhere, the list sets none, and the row's words
    say to name one."""
    keep = _drops_kept(drop)
    passing = [v.strip() for v in passed if v.strip()]
    if not any(v.casefold() == CHECKED_TRAILER.casefold() for v in passing):
        passing.append(CHECKED_TRAILER)
    sets = [word for key, kept in ((DROP_KEY, keep), (PASS_KEY, passing)) for v in kept
            for word in ("--set", f"{key}={v}")]
    return ([*("moxi", "publishing", "enable", root), *sets] if public else
            [*("moxi", "repo", "git-hooks", "add", root, "publishing/message"), *sets])


def _later_hook_fix(root: str, drop, passed, *, public: bool = True) -> dict:
    """The later-hook row's fix: `later_hook_command`, or, with no other drop key to keep,
    that command in the words with the key to name, and no command."""
    command = later_hook_command(root, drop, passed, public=public)
    if _drops_kept(drop):
        return {"fix_words": f"Stop dropping the {CHECKED_TRAILER} line and let it pass, "
                             "keeping the other trailers dropped",
                "fix_command": command}
    # The key to name is the person's, so the line with it is no command.
    return {"fix_words": f"Name a trailer other than {CHECKED_TRAILER} for the message piece "
                         "to drop, since a list with none reads as the seed, and let "
                         f"{CHECKED_TRAILER} pass: "
                         + pasted_line([*command, "--set", f"{DROP_KEY}=KEY"])}


def _identity_rows(root: str, name: str) -> Iterator[Row]:
    """`warn` when the repo commits as someone other than secrets' `author.*`: the push
    piece's leftover-key refusal reads only the repo's own commits, so it reads none."""
    from moxi_secrets import SetUnavailable

    from moxi_publishing import flag, push

    try:
        own = push._own_identity()
    except SetUnavailable:
        return  # the once row on the private names list says so
    if own is None:
        return
    mine = (flag.config_get(root, "user.name") or "", flag.config_get(root, "user.email")
            or "")
    if push._same(mine, own):
        return
    key, want, have = (("email", own[1], mine[1]) if own[1] else ("name", own[0], mine[0]))
    yield Row(MODULE, name, "warn",
              f"the repo's user.{key} ({have or 'unset'}) isn't secrets' author.{key} "
              f"({want}), so the push piece reads no commit as the repo's own and never "
              "refuses a leftover drop-trailer or pass-trailer key",
              problem="The repo's author differs from secrets', so its pushes aren't checked "
                      "for leftover trailer settings",
              fix_words=f"Commit here as secrets' author, or set secrets' author.{key} to "
                        "the repo's instead",
              fix_command=["git", "-C", root, "config", f"user.{key}", want])


#: The words of the workflow rows' fix: the write replaces each file that differs.
_WRITE_WORDS = ("Write publishing's workflow files, which replaces any edit of yours in them, "
                "then commit them")


def _warn_rows(root: str, name: str) -> Iterator[Row]:
    from moxi_publishing import flag, release

    yield from _identity_rows(root, name)
    if not flag.config_get(root, flag.GITHUB):
        yield Row(MODULE, name, "warn",
                  f"{flag.GITHUB} is unset, so the tag gate and github show have no repo",
                  problem="The repo's GitHub name is not set, so publishing cannot check its "
                          "tags or its state on GitHub",
                  fix_words=_github_words(root))
    write = ["moxi", "publishing", "workflows", "write", root]
    for file in release.WORKFLOWS:
        path = os.path.join(root, *release.WORKFLOW_DIR.split("/"), file)
        try:
            with open(path, "rb") as fh:
                same = release.is_template(fh.read(), file)
        except FileNotFoundError:
            # The scan's file is the server-side check of every push; the release file
            # matters only to a repo that releases.
            if file == release.SCAN_WORKFLOW:
                yield Row(MODULE, name, "warn",
                          f"{release.WORKFLOW_DIR}/{file} is missing, so GitHub scans no "
                          "push for what the pieces refuse",
                          problem="The repo lacks the workflow that has GitHub scan each "
                                  "push for what the pieces refuse",
                          fix_words=_WRITE_WORDS, fix_command=write)
            continue
        except OSError as exc:
            yield Row(MODULE, name, "warn", f"{release.WORKFLOW_DIR}/{file} can't be read: "
                                            f"{exc}",
                      problem="A GitHub workflow file publishing writes cannot be read, so "
                              "publishing cannot check it",
                      fix_words="Make the workflow file the detail names readable")
            continue
        if not same:
            yield Row(MODULE, name, "warn",
                      f"{release.WORKFLOW_DIR}/{file} differs from publishing's template",
                      problem="A GitHub workflow file differs from the one publishing "
                              "writes, so its checks may not run as meant",
                      fix_words=_WRITE_WORDS, fix_command=write)


def _github_words(root: str) -> str:
    """How to name the repo's GitHub repo: a line with `OWNER/REPO` to fill in."""
    return ("Name the repo's GitHub repo with "
            + pasted_line(["moxi", "publishing", "enable", root, "--github", "OWNER/REPO"]))


def _once_rows() -> Iterator[Row]:
    from moxi import files
    from moxi_secrets import SetUnavailable, private_names

    from moxi_publishing import flag, push

    warning = flag._names_empty()
    if warning:
        try:
            private_names()
        except SetUnavailable:
            yield Row(MODULE, "private names", "warn", warning.removeprefix("warning: "),
                      problem="Secrets' private names list cannot be read, so the pieces "
                              "refuse every commit",
                      fix_words="Check the secrets settings to see what is wrong, then "
                                "correct it",
                      fix_command=["moxi", "config", "secrets", "check"])
        else:
            yield Row(MODULE, "private names", "warn", warning.removeprefix("warning: "),
                      problem="Secrets' private names list is empty, so no private name is "
                              "refused",
                      fix_words="Add your private names to the list with moxi config set "
                                "secrets private_names.words --add NAME")
    log = push.log_path()
    where = log if log.exists() else next((p for p in log.parents if p.exists()), None)
    if where is None or not files.writable(where):
        yield Row(MODULE, "push log", "warn",
                  f"{log} can't be written, so the push piece refuses every push",
                  problem="Publishing cannot write its push log, so the push piece refuses "
                          "every push",
                  fix_words=f"Make {where or log.parent} writable")

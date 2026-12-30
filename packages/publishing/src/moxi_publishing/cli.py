"""`moxi publishing`: guard a public repo, from the command line.

    moxi publishing enable PATH [--github OWNER/REPO] [--set KEY=VALUE]...
    moxi publishing disable PATH
    moxi publishing clean-history enable|disable PATH
    moxi publishing approval enable PATH --branch PATTERN [--branch PATTERN]...
    moxi publishing approval disable PATH
    moxi publishing project-add enable|disable PATH
    moxi publishing list [--json]
    moxi publishing scan [PATH] [--rev REV] [--from REV] [--ci]
    moxi publishing bump PACKAGE... [--part patch|minor|major] [--path PATH]
    moxi publishing tag PACKAGE [--rev REV] [--remote NAME] [--excuse JOB=REASON]...
                            [--path PATH]
    moxi publishing ci gate TAG [--github OWNER/REPO] [--artifact DIR]
    moxi publishing ci notes TAG
    moxi publishing ci siblings TAG --artifact DIR [--resolution highest|lowest-direct]
    moxi publishing github show [PATH]
    moxi publishing github apply [PATH]
    moxi publishing workflows write [PATH]

PATH is a path inside the repo; with the projects module installed it may also be a
project key. Exit codes: 0 done, 1 failed, 2 usage, 3 refused.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from moxi import exit as codes

_SETS_HELP = (
    "set a piece's setting in this repo: drop-trailer and pass-trailer (the message "
    "piece), main, protected, free-ref and standing-branch (the push piece); "
    "word-required= removes that retired setting. Every --set for "
    "one key together give that key's whole list, replacing its seed or what the repo "
    "had; KEY= alone removes the key; keys you don't name are kept. A key on pass-trailer "
    "is never dropped, even when drop-trailer holds it too.")


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog, description="Keep private text out of a public git repo.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True
    p = verbs.add_parser(
        "enable", help="mark a repo public and register the three guards",
        description="Mark the repo at PATH public (moxi-publishing.public in its git "
                    "config) and register the message, content and push pieces, turning "
                    "clean history on as clean-history enable does. Where a "
                    "piece is first registered its settings start from publishing's "
                    "defaults.* config keys; a repo enabled again keeps the settings it "
                    "has.")
    p.add_argument("path", metavar="PATH")
    p.add_argument("--github", metavar="OWNER/REPO",
                   help="the GitHub repo (default: read from origin when it is GitHub)")
    p.add_argument("--set", dest="sets", action="append", default=[], metavar="KEY=VALUE",
                   help=_SETS_HELP)
    p = verbs.add_parser(
        "disable", help="remove the push guard, then the public flag",
        description="Remove the push piece from the repo at PATH, then its public flag, "
                    "then clean history where enable turned it on or the repo has no "
                    "clean flag. A repo that kept a clean history before it was public "
                    "keeps it.")
    p.add_argument("path", metavar="PATH")
    p = verbs.add_parser(
        "clean-history", help="keep a repo's history publishable, public or not",
        description="Keep the history of the repo at PATH publishable without marking it "
                    "public: the message piece (which drops the trailers you name, "
                    "Claude-Session among them) and the content piece, and repo's "
                    "commit-rules piece refusing publishing's defaults.refused_trailers.")
    steps = p.add_subparsers(dest="step", metavar="STEP")
    steps.required = True
    s = steps.add_parser(
        "enable", help="turn clean history on",
        description="Register the message and content pieces, add each key of "
                    "defaults.refused_trailers to commit-rules' refused-trailer "
                    "(registering commit-rules where it isn't), then write "
                    "moxi-publishing.clean. Keys the repo already refuses are kept.")
    s.add_argument("path", metavar="PATH")
    s = steps.add_parser(
        "disable", help="turn clean history off",
        description="Remove the two pieces and the flag, and take back out only the "
                    "refused-trailer keys enable added; commit-rules goes only when "
                    "enable registered it and nothing else is set there. Refused in a "
                    "public repo, which always keeps clean history.")
    s.add_argument("path", metavar="PATH")
    p = verbs.add_parser(
        "approval", help="ask for the word before an agent pushes some branches",
        description="The approval piece: a push run inside an agent's session that "
                    "creates, moves or deletes a branch a pattern names, or any tag, "
                    "needs MOXI_PUBLISHING_PUSH_WORD matching push.word_pattern. A push "
                    "from your own terminal or a Moxi unit needs none. It reads no "
                    "public or clean flag.")
    steps = p.add_subparsers(dest="step", metavar="STEP")
    steps.required = True
    s = steps.add_parser(
        "enable", help="guard the branches named",
        description="Register the approval piece in the repo at PATH with these branch "
                    "patterns, replacing those it had.")
    s.add_argument("path", metavar="PATH")
    s.add_argument("--branch", dest="branches", action="append", default=[],
                   metavar="PATTERN", required=True,
                   help="a branch name in which *, ? and [...] are wildcards; '*' alone "
                        "is every branch. Give it once per pattern")
    s = steps.add_parser("disable", help="remove push approval",
                         description="Remove the approval piece from the repo at PATH.")
    s.add_argument("path", metavar="PATH")
    p = verbs.add_parser(
        "project-add", help="let a project add turn a repo's choices on, or not",
        description="Whether moxi projects add may turn clean history and push approval "
                    "on in the repo at PATH, by its answers or the project_add.* "
                    "presets. disable marks the repo left out (moxi-publishing.left-out "
                    "in its git config); the add then leaves both off and says why. "
                    "Neither step turns anything on or off itself.")
    steps = p.add_subparsers(dest="step", metavar="STEP")
    steps.required = True
    s = steps.add_parser("disable", help="leave the repo out of project add",
                         description="Mark the repo at PATH left out of project add.")
    s.add_argument("path", metavar="PATH")
    s = steps.add_parser("enable", help="let project add act in the repo again",
                         description="Remove the left-out mark from the repo at PATH.")
    s.add_argument("path", metavar="PATH")
    p = verbs.add_parser(
        "list", help="every repo with clean history, push approval or the public flag",
        description="Every repo repo has indexed that keeps a clean history, has push "
                    "approval, is marked public or is left out of project add: its "
                    "choices, whether its next push owes a full scan, then each piece's "
                    "state and settings.")
    p.add_argument("--json", action="store_true", help="print JSON")
    p = verbs.add_parser(
        "scan", help="scan a commit's whole tree for text a public repo can't hold",
        description="Read every file of the tree at REV as git stores it, whatever "
                    "attributes say, and every path name, through secrets' credentials "
                    "and private names sets and the provenance rules, with the "
                    "allowlists of that tree. Prints one line per hit; exits 3 when "
                    "there is one.")
    p.add_argument("path", metavar="PATH", nargs="?", default=".",
                   help="a path inside the repo, or a project key (default: here)")
    p.add_argument("--rev", default="HEAD", help="the commit or tree (default: HEAD)")
    p.add_argument("--from", dest="from_rev", metavar="REV",
                   help="also read each commit of REV..--rev whole: its message and every "
                        "header (author, committer, a merged signed tag). When --rev names "
                        "an annotated tag, its message and tagger are read either way")
    p.add_argument("--ci", action="store_true",
                   help="leave out the private names list and the private allowlist, "
                        "which only your machine has")
    p = verbs.add_parser(
        "bump", help="set the release version of packages, for one commit",
        description="For each PACKAGE: set its project.version to the release's and its "
                    "floors on the other packages it requires, date its CHANGELOG's "
                    "## Unreleased section and open a new one above it, move its README's "
                    "links into the repository to the new release tag; then run uv lock, "
                    "and print the order to tag the packages in. The edits are left "
                    "unstaged. The version comes from the CHANGELOG: one its newest dated "
                    "heading names is raised by --part; an undated one is released as it "
                    "stands, unless the raise is higher. A floor in dependencies rises to "
                    "the version the run leaves in the tree; one in an extra does so only "
                    "when that package is in the run or released at that version. Refuses, "
                    "changing nothing, a run that leaves out a package its packages' "
                    "dependencies need, directly or through others, that has unreleased "
                    "changes (it prints the command that takes them along), a version "
                    "below the newest dated one, a package the tag gate's ready check would "
                    "refuse, a CHANGELOG with no ## Unreleased heading, more than one or an "
                    "empty one, a floor to set on a requirement written with a clause other "
                    "than >= and <, a requirement whose ceiling the new version would not "
                    "meet, and a cycle in the packages' dependencies.")
    p.add_argument("packages", metavar="PACKAGE", nargs="+")
    p.add_argument("--part", choices=("patch", "minor", "major"), default="patch",
                   help="the part of the newest dated version to raise (default: patch)")
    p.add_argument("--path", default=".", metavar="PATH",
                   help="a path inside the work tree, or a project key (default: here)")
    p = verbs.add_parser(
        "tag", help="run the tag gate and make a package's release tag",
        description="Run the tag gate for PACKAGE at REV (default: the tip of main as "
                    "the remote's tracking ref has it) and, when every check passes, make "
                    "its annotated release tag, <distribution>-v<version>, whose message "
                    "is the CHANGELOG section, then an Excused: JOB (REASON) line for each "
                    "--excuse. Pushes nothing. Exits 3 when the gate refuses, or would "
                    "not take an excuse given.")
    p.add_argument("package", metavar="PACKAGE")
    p.add_argument("--rev", metavar="REV", help="the commit to tag (default: main's tip)")
    p.add_argument("--remote", default="origin", metavar="NAME",
                   help="the remote whose tracking ref holds main (default: origin)")
    p.add_argument("--excuse", action="append", default=[], metavar="JOB=REASON",
                   help="excuse the full-jobs job JOB, which did not pass on a system "
                        "excusable-systems names, for REASON, one line of public text; "
                        "repeatable")
    p.add_argument("--path", default=".", metavar="PATH",
                   help="a path inside the repo, or a project key (default: here)")
    p = verbs.add_parser("ci", help="the release workflow's steps",
                         description="The steps the release workflow runs on a tag.")
    steps = p.add_subparsers(dest="step", metavar="STEP")
    steps.required = True
    s = steps.add_parser(
        "gate", help="run the tag gate on a pushed tag",
        description="Run the tag gate on TAG, with main read from origin/<the "
                    "repository's default branch>. Given --artifact, the index may hold "
                    "files of the version only when each is one of the build's. Each "
                    "job the gate excused goes in the step summary GITHUB_STEP_SUMMARY "
                    "names, when it names one.")
    s.add_argument("tag", metavar="TAG")
    s.add_argument("--github", metavar="OWNER/REPO",
                   help="the GitHub repo (default: moxi-publishing.github)")
    s.add_argument("--artifact", metavar="DIR", help="the directory of the build's files")
    s = steps.add_parser("notes", help="print the CHANGELOG section of a tag's version",
                         description="Print the CHANGELOG section of TAG's version, read "
                                     "at the tagged commit, then each job the tag's "
                                     "message excuses that the gate takes, with its "
                                     "reason: a job whose latest attempt in main's run "
                                     "did not pass. GitHub is read only when the "
                                     "message excuses a job. Notes too long for a GitHub "
                                     "Release have the section cut at an entry's end, "
                                     "closed by a line naming the CHANGELOG at TAG, "
                                     "linked on the --github repo.")
    s.add_argument("tag", metavar="TAG")
    s.add_argument("--github", metavar="OWNER/REPO",
                   help="the GitHub repo (default: moxi-publishing.github)")
    s = steps.add_parser(
        "siblings", help="test the built package against its published siblings",
        description="Run the package's whole test suite from a fresh venv holding only "
                    "its wheel from DIR, the extras whose sibling requirements a "
                    "published version admits (the others are reported), the published "
                    "siblings, and its dev group's test tools at uv.lock's versions, "
                    "with moxi-dev from the checkout without its requirements when "
                    "the dev group names it; "
                    "first at the newest published siblings it admits, then at the "
                    "lowest set that resolves, reporting a floor the resolver raised. "
                    "The run fails when the package imports from anywhere but the venv's "
                    "site-packages. Exits 3 when a required sibling has no published "
                    "version it admits.")
    s.add_argument("tag", metavar="TAG")
    s.add_argument("--artifact", metavar="DIR", required=True,
                   help="the directory of the build's files")
    s.add_argument("--resolution", choices=("highest", "lowest-direct"),
                   help="run once, at this resolution only (default: both)")
    p = verbs.add_parser("github", help="the GitHub rulesets and settings of a public repo",
                         description="The rulesets and settings a public repo expects of "
                                     "GitHub, read or written with gh.")
    steps = p.add_subparsers(dest="step", metavar="STEP")
    steps.required = True
    for step, short, text in (
            ("show", "print how GitHub differs from what a public repo expects",
             "Read the rulesets, secret scanning, the pypi environment and the "
                     "default branch of the repo's GitHub repo (moxi-publishing.github) "
                     "with gh, and print each field unlike what a public repo expects. "
                     "The index's trusted publishers can't be read from GitHub; it says "
                     "what each needs."),
            ("apply", "write the rulesets and settings that differ",
             "Write with gh each ruleset and setting that show finds different. "
                      "It deletes no ruleset and changes no branch: it prints those for "
                      "you to do. The pypi environment's reviewer is the account gh is "
                      "signed in as.")):
        s = steps.add_parser(step, help=short, description=text)
        s.add_argument("path", metavar="PATH", nargs="?", default=".",
                       help="a path inside the repo, or a project key (default: here)")
    p = verbs.add_parser("workflows", help="the workflow files of a public repo",
                         description="The release and public scan workflow files.")
    steps = p.add_subparsers(dest="step", metavar="STEP")
    steps.required = True
    s = steps.add_parser(
        "write", help="write the release and public scan workflow files",
        description="Write .github/workflows/publishing.yml and release.yml into the "
                    "repo at PATH from publishing's templates, replacing what is there.")
    s.add_argument("path", metavar="PATH", nargs="?", default=".",
                   help="a path inside the repo, or a project key (default: here)")
    return parser


def _release(args, prog: str) -> int:
    from moxi_publishing import flag, release

    try:
        if args.verb == "bump":
            result = release.bump(args.path, args.packages, part=args.part)
        elif args.verb == "tag":
            result = release.tag(args.path, args.package, rev=args.rev, remote=args.remote,
                                 excuses=args.excuse)
        elif args.verb == "workflows":
            result = release.workflows_write(args.path)
        elif args.verb == "github":
            from moxi_publishing import github

            result = (github.show if args.step == "show" else github.apply)(args.path)
        elif args.step == "gate":
            result = release.ci_gate(".", args.tag, github=args.github,
                                     artifact=args.artifact)
        elif args.step == "siblings":
            result = release.ci_siblings(".", args.tag, artifact=args.artifact,
                                         resolution=args.resolution)
        else:
            result = release.ci_notes(".", args.tag, github=args.github)
    except flag.Failure as exc:
        print(f"{prog}: {exc.text}", file=sys.stderr)
        return exc.code
    for line in result.lines:
        print(line)
    return result.code


def _scan(args, prog: str) -> int:
    from moxi.config import ConfigError
    from moxi_secrets import AllowlistError, SetUnavailable

    from moxi_publishing import content, flag, tags

    try:
        root = flag.work_tree(args.path)
        refused = content.scan_tree(root, args.rev, ci=args.ci)
        from moxi_publishing import push

        refused += push.judge_history(tags.repo_git(root), args.rev, args.from_rev,
                                      sets=content.CI_SETS if args.ci else content.SETS)
    except flag.Failure as exc:
        print(f"{prog}: {exc.text}", file=sys.stderr)
        return exc.code
    except (content.ScanError, SetUnavailable, AllowlistError, ConfigError, OSError) as exc:
        print(f"{prog}: the tree can't be scanned: {exc}", file=sys.stderr)
        return codes.ERROR
    for line in refused:
        print(line)
    if refused:
        print(f"{prog}: {len(refused)} hit(s) a public repo can't hold", file=sys.stderr)
        return codes.REFUSED
    return codes.OK


def _print_listing(repos: list[dict]) -> None:
    if not repos:
        print("no repo keeps a clean history, has push approval, is marked public or is "
              "left out of project add")
        return
    for repo in repos:
        print(repo["root"] + (f" (github {repo['github']})" if repo["github"] else ""))
        approval = (" ".join(repo["approval"]) or "no branch, tags only"
                    if repo["approval"] is not None else "off")
        print(f"  public: {'yes' if repo['public'] else 'no'}; clean history: "
              f"{'yes' if repo['clean'] else 'no'}; push approval: {approval}"
              + ("; project add: left out" if repo["left_out"] else ""))
        if repo["full_scan_owed"]:
            print("  full scan owed at the next push: the private names changed since a "
                  "branch's last whole-tree scan passed here, or none has run yet")
        for piece, state in repo["pieces"].items():
            if state is None:
                print(f"  {piece}: missing")
                continue
            settings = "; ".join(f"{k}={','.join(v)}"
                                 for k, v in sorted(state["settings"].items()))
            print(f"  {piece}: {'enabled' if state['enabled'] else 'disabled'}"
                  + (f" ({settings})" if settings else ""))


def main(argv: Sequence[str] | None = None, prog: str = "moxi publishing") -> int:
    from moxi_publishing import flag

    args = _parser(prog).parse_args(argv)
    if args.verb == "scan":
        return _scan(args, prog)
    if args.verb in ("bump", "tag", "ci", "workflows", "github"):
        return _release(args, prog)
    try:
        if args.verb == "enable":
            lines = flag.enable(args.path, github=args.github, sets=args.sets)
        elif args.verb == "disable":
            lines = flag.disable(args.path)
        elif args.verb == "clean-history":
            from moxi_publishing import clean

            lines = (clean.enable if args.step == "enable" else clean.disable)(args.path)
        elif args.verb == "approval":
            from moxi_publishing import approval

            lines = (approval.enable(args.path, args.branches) if args.step == "enable"
                     else approval.disable(args.path))
        elif args.verb == "project-add":
            from moxi_publishing import projects_link

            lines = (projects_link.let_in(args.path) if args.step == "enable"
                     else projects_link.leave_out(args.path))
        else:
            repos = flag.listing()
            if args.json:
                print(json.dumps(repos, indent=2))
            else:
                _print_listing(repos)
            return codes.OK
    except flag.Failure as exc:
        print(f"{prog}: {exc.text}", file=sys.stderr)
        return exc.code
    for line in lines:
        print(line)
    return codes.OK


if __name__ == "__main__":
    sys.exit(main())

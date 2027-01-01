"""The page look: which build's reviewer owes a look at its changed pages, read at a
head from a real git repo and the entries a commission and a report write."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest

from moxi_rounds import (builds, checking, commissioning, finish_gates, fixes, log,
                         opening, page_look, report_block, skips, steps, verdicts)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.errors import Refused
from moxi_rounds.gitreads import Git

ROUND = "proj-a/a-round"
#: The id of the one finding a report here lists.
FINDING = "L" + "1"


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, whose root is the test's git repo, keeping its rounds under
    a notes folder of its own."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def configure(write_config):
    """`configure(extra="")`: proj-a's check, with `extra` lines of its table."""
    command = shlex.join([sys.executable, "-c", "print('the check passed')"])

    def write_it(extra: str = "") -> None:
        write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(command)} }}\n"
                     f"{extra}")

    write_it()
    return write_it


@pytest.fixture
def opened(repo, configure, tmp_path):
    """The round, in the `fix` flow, which has `render` and `verify-build`. Returns the
    round's log."""
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    return log.round_log(tmp_path / "notes" / "rounds" / "a-round")


def declare(path: Path, *, pages: tuple[str, ...] = ()) -> None:
    stage = {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}
    if pages:
        stage["render_pages"] = list(pages)
    log.append(path, "stage.declared", stage, by="planner")


def commission(repo):
    """B1 commissioned; gives the git repo of its worktree."""
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    return type(repo)(made.worktree)


def folded(path: Path) -> states.State:
    return states.fold(log.read_round(path))


def owed(path: Path, repo, head: str) -> page_look.Owed:
    state = folded(path)
    return page_look.owed(state, builds.current(state, "B1"), Git(repo.root), head=head)


def looked(path: Path, head: str, *pages: str, verdict: str = "publishable") -> None:
    """A build report's verdict at `head` that lists a look at each of `pages`."""
    log.append(path, "verdict.recorded",
               {"kind": report_block.BUILD, "verdict": verdict,
                "pass": report_block.FULL, "stage": "B1", "head": head, "by": "critic",
                "findings": [], "looks": [{"page": one, "saw": "whole at 390 and 1280"}
                                          for one in pages]}, by="critic")


def judged(path: Path, head: str, *, mark: str | None = "0123456789abcdef") -> None:
    """A publishable render report's verdict at `head`, naming the set of `mark` its
    judge read; with `mark` None, a report that names no set."""
    fields = {"kind": report_block.STEP, "step": "render", "verdict": "publishable",
              "pass": report_block.FULL, "stage": "B1", "head": head, "by": "judge",
              "findings": []}
    if mark is not None:
        fields["set"] = mark
    log.append(path, "verdict.recorded", fields, by="judge")


def test_a_page_file_changed_with_no_command_owes_a_look(opened, repo):
    declare(opened)
    work = commission(repo)
    first = work.commit("site/index.html", "<p>hello</p>")
    tip = work.commit("notes.txt", "no page here")

    found = owed(opened, repo, tip)

    assert found.owed
    assert (found.commits, found.paths, found.pages) == ((first,), ("site/index.html",), ())
    assert found.since == builds.current(folded(opened), "B1").base
    assert "change page files (site/index.html)" in found.why
    text = page_look.said(found)
    assert text.startswith("B1 changes page files (site/index.html), and proj-a has no "
                           "way yet to take their pictures, so its reviewer looks: open "
                           f"each changed page in a browser at {tip[:12]} and add a "
                           "[[look]] for it to the report")
    assert "page = the page you opened, saw = what you saw" in text


def test_a_build_that_changes_no_page_file_owes_no_look(opened, repo):
    declare(opened)
    work = commission(repo)
    tip = work.commit("notes.txt", "no page here")

    found = owed(opened, repo, tip)

    assert (found.owed, found.commits) == (False, ())
    assert "no commit since" in found.why


def test_a_command_at_commission_leaves_the_pages_to_the_judge(opened, repo, configure):
    configure('render = { command = ["shots", "{shots}"] }\n')
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")

    found = owed(opened, repo, tip)

    assert not found.owed
    assert found.why == "no page look owed: a judge reads the pictures of its pages"


def test_a_build_commissioned_before_config_keys_owes_no_look(opened, repo, monkeypatch):
    real = commissioning._recorded_render

    def older(settings, repo_key):
        found = real(settings, repo_key)
        found.pop("config_keys")
        return found

    monkeypatch.setattr(commissioning, "_recorded_render", older)
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")

    found = owed(opened, repo, tip)

    assert not found.owed
    assert found.why == ("no page look owed: commissioned before the page look was "
                         "recorded")


def test_render_off_at_commission_owes_no_look(opened, repo, configure):
    configure("render = { enabled = false }\n")
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")

    found = owed(opened, repo, tip)

    assert not found.owed
    assert found.why == "no page look owed: render.enabled was false at commission"


def test_a_skipped_verify_build_owes_no_look(opened, repo, monkeypatch):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")
    monkeypatch.setattr(skips, "is_skipped",
                        lambda _state, step, stage=None: step == "verify-build")

    found = owed(opened, repo, tip)

    assert not found.owed
    assert found.why == "no page look owed: verify-build is skipped for B1"


def test_a_look_at_the_head_answers_until_a_later_commit_changes_a_page(opened, repo):
    declare(opened)
    work = commission(repo)
    seen = work.commit("page.html", "<p>a page</p>")
    looked(opened, seen, "http://127.0.0.1:8000/page.html")

    assert not owed(opened, repo, seen).owed
    other = work.commit("notes.txt", "no page here")
    assert not owed(opened, repo, other).owed

    tip = work.commit("style.css", "p { color: red }")
    found = owed(opened, repo, tip)
    assert found.owed
    assert (found.since, found.commits, found.paths) == (seen, (tip,), ("style.css",))


def test_a_fold_first_report_with_a_look_is_the_last_look(opened, repo):
    declare(opened)
    work = commission(repo)
    seen = work.commit("page.html", "<p>a page</p>")
    looked(opened, seen, "page.html", verdict="fold-first")

    assert not owed(opened, repo, seen).owed


def test_a_look_off_the_line_owes_another(opened, repo):
    declare(opened)
    work = commission(repo)
    gone = work.commit("page.html", "<p>a page</p>")
    looked(opened, gone, "page.html")
    work.git("reset", "-q", "--hard", "HEAD~1")
    tip = work.commit("notes.txt", "no page here")

    found = owed(opened, repo, tip)

    assert found.owed
    assert f"the last look at {gone[:12]} is not on B1's line" in found.why


def test_a_render_verdict_with_a_set_later_on_the_line_counts_for_the_paths(opened, repo):
    declare(opened)
    work = commission(repo)
    judged_at = work.commit("page.html", "<p>a page</p>")
    judged(opened, judged_at)
    tip = work.commit("notes.txt", "no page here")

    found = owed(opened, repo, tip)

    assert not found.owed
    assert found.since == judged_at


def test_a_render_verdict_with_no_set_leaves_the_look_owed_from_the_base(opened, repo):
    declare(opened)
    work = commission(repo)
    page = work.commit("page.html", "<p>a page</p>")
    judged(opened, page, mark=None)
    tip = work.commit("notes.txt", "no page here")

    found = owed(opened, repo, tip)

    assert found.owed
    assert found.since == builds.current(folded(opened), "B1").base
    assert (found.commits, found.paths) == ((page,), ("page.html",))


def test_a_render_report_with_no_set_after_one_with_a_set_leaves_the_start_there(
        opened, repo):
    declare(opened)
    work = commission(repo)
    read = work.commit("page.html", "<p>a page</p>")
    judged(opened, read)
    stray = work.commit("other.html", "<p>another</p>")
    judged(opened, stray, mark=None)
    tip = work.commit("notes.txt", "no page here")

    found = owed(opened, repo, tip)

    assert found.owed
    assert (found.since, found.commits, found.paths) == (read, (stray,), ("other.html",))


def test_a_render_verdict_before_the_last_look_does_not_move_it(opened, repo):
    declare(opened)
    work = commission(repo)
    judged_at = work.commit("page.html", "<p>a page</p>")
    judged(opened, judged_at)
    seen = work.commit("other.html", "<p>another</p>")
    looked(opened, seen, "other.html")
    tip = work.commit("page.html", "<p>changed</p>")

    found = owed(opened, repo, tip)

    assert found.owed
    assert (found.since, found.paths) == (seen, ("page.html",))


def test_a_stage_that_names_pages_owes_by_every_commit_and_each_name(opened, repo):
    declare(opened, pages=("site", "site:about.html"))
    work = commission(repo)
    tip = work.commit("notes.txt", "no page here")

    found = owed(opened, repo, tip)

    assert found.owed
    assert (found.paths, found.pages) == ((), ("site", "site:about.html"))
    assert page_look.missing(found, ["site"]) == ("site:about.html",)
    assert page_look.missing(found, ["site", "site:about.html"]) == ()
    text = page_look.said(found, left=["site:about.html"])
    assert text.startswith("B1 names its pages (site, site:about.html), and proj-a")
    assert text.endswith("these still need one: site:about.html")


def test_a_report_with_no_look_leaves_one_missing(opened, repo):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")

    found = owed(opened, repo, tip)

    assert page_look.missing(found, []) == ("",)
    assert page_look.missing(found, ["http://127.0.0.1:8000/"]) == ()


def test_a_build_reports_looks_are_read_and_recorded(opened, repo, tmp_path):
    report = tmp_path / "report.md"
    report.write_text("# report\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'switches = "none"', 'verdict = "publishable"',
        'pass = "full"', 'by = "critic"', 'model = "a-model"', 'stage = "B1"',
        f'head = "{"0" * 40}"', "", "[[look]]", 'page = "site:about.html"',
        'saw = "the heading is whole at 390 wide"']) + "\n```\n", encoding="utf-8")

    block = report_block.read(report)

    [one] = block.looks
    assert (one.page, one.saw) == ("site:about.html", "the heading is whole at 390 wide")
    assert verdicts.lists(block)["looks"] == [
        {"page": "site:about.html", "saw": "the heading is whole at 390 wide"}]


def test_a_look_with_an_empty_saw_is_refused(tmp_path):
    from moxi_rounds.errors import BadBlock

    report = tmp_path / "report.md"
    report.write_text("# report\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'switches = "none"', 'verdict = "publishable"',
        'pass = "full"', 'by = "critic"', 'model = "a-model"', 'stage = "B1"',
        f'head = "{"0" * 40}"', "", "[[look]]", 'page = "site"', 'saw = ""']) + "\n```\n",
        encoding="utf-8")

    with pytest.raises(BadBlock, match="saw"):
        report_block.read(report)


def test_a_step_report_takes_no_look(tmp_path):
    from moxi_rounds.errors import BadBlock

    report = tmp_path / "report.md"
    report.write_text("# report\n\n```toml rounds\n" + "\n".join([
        'kind = "step"', 'step = "render"', 'verdict = "publishable"',
        'pass = "full"', 'by = "judge"', 'model = "a-model"', 'stage = "B1"',
        f'head = "{"0" * 40}"', "", "[[look]]", 'page = "site"', 'saw = "fine"'])
        + "\n```\n", encoding="utf-8")

    with pytest.raises(BadBlock, match="look"):
        report_block.read(report)


def test_the_recorded_looks_fold_into_the_verdict(opened, repo):
    declare(opened)
    work = commission(repo)
    seen = work.commit("page.html", "<p>a page</p>")
    looked(opened, seen, "page.html")

    [verdict] = folded(opened).verdicts

    assert verdict.looks == ({"page": "page.html", "saw": "whole at 390 and 1280"},)


# -- what refuses ---------------------------------------------------------------------

def report(path: Path, head: str, *pages: str, verdict: str = "publishable",
           finding: str | None = None, name: str = "report") -> Path:
    """A build report by `critic` at `head`, with a look at each of `pages`; with
    `finding`, the minor `FINDING` in that state."""
    lines = ['kind = "build"', 'switches = "none"', f'verdict = "{verdict}"',
             'pass = "full"', 'by = "critic"', 'model = "a-model"', 'stage = "B1"',
             f'head = "{head}"']
    if finding is not None:
        lines += ["", "[[finding]]", f'id = "{FINDING}"', 'severity = "minor"',
                  f'state = "{finding}"', 'text = "the label wraps early"']
        if finding == "open":
            lines.append('goes = "fix"')
    for one in pages:
        lines += ["", "[[look]]", f"page = {json.dumps(one)}",
                  'saw = "whole at 390 and 1280 wide, nothing overlaps"']
    made = path.parent / f"{name}.md"
    made.write_text("# report\n\n```toml rounds\n" + "\n".join(lines) + "\n```\n",
                    encoding="utf-8")
    return made


def seen(path: Path):
    return checking.seen_of(folded(path), ROUND, settings=own.load())["B1"]


def verify_row(path: Path) -> steps.Step:
    state = folded(path)
    return steps.one(state, "verify-build", "B1", name=ROUND,
                     seen=checking.seen_of(state, ROUND, settings=own.load()))


def gates(path: Path) -> list[int]:
    state = folded(path)
    return [one.number for one in finish_gates.unmet(state, "B1", seen=seen(path),
                                                     name=ROUND)]


def test_verdict_refuses_a_publishable_report_of_a_page_change_until_it_lists_a_look(
        opened, repo):
    declare(opened)
    work = commission(repo)
    tip = work.commit("site/index.html", "<p>hello</p>")
    checking.check(ROUND, "B1", by="coder")

    with pytest.raises(Refused) as refused:
        verdicts.record(ROUND, report(opened, tip, name="bare"), by="critic")
    [unmet] = [one for one in refused.value.unmet if "[[look]]" in one.reason]
    assert unmet.reason.startswith(
        "B1 changes page files (site/index.html), and proj-a has no way yet to take "
        "their pictures, so its reviewer looks: open each changed page in a browser at "
        f"{tip[:12]} and add a [[look]] for it to the report, page = the page you "
        "opened, saw = what you saw")
    assert "moxi rounds verdict proj-a/a-round" in unmet.fix
    assert seen(opened).look.owed
    assert verify_row(opened).state != steps.DONE
    assert finish_gates.VERIFIED in gates(opened)

    verdicts.record(ROUND, report(opened, tip, "http://127.0.0.1:8000/"), by="critic")

    assert not seen(opened).look.owed
    assert verify_row(opened).state == steps.DONE
    assert finish_gates.VERIFIED not in gates(opened)


def test_finish_refuses_again_after_a_later_commit_changes_the_page(opened, repo):
    declare(opened)
    work = commission(repo)
    first = work.commit("site/index.html", "<p>hello</p>")
    checking.check(ROUND, "B1", by="coder")
    verdicts.record(ROUND, report(opened, first, "site/index.html"), by="critic")
    assert finish_gates.VERIFIED not in gates(opened)

    tip = work.commit("site/index.html", "<p>hello again</p>")
    checking.check(ROUND, "B1", by="coder")

    row = verify_row(opened)
    assert row.state == steps.READY
    assert any(one.startswith("B1 changes page files (site/index.html)")
               for one in row.owes)
    assert finish_gates.VERIFIED in gates(opened)
    with pytest.raises(Refused, match=r"\[\[look\]\]"):
        verdicts.record(ROUND, report(opened, tip, name="again"), by="critic")


def test_a_fold_first_report_is_taken_without_a_look(opened, repo):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")

    verdicts.record(ROUND, report(opened, tip, verdict="fold-first", finding="open"),
                    by="critic")

    assert seen(opened).look.owed


def test_a_look_with_no_page_change_since_is_kept_under_the_leads_mark(opened, repo):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")
    verdicts.record(ROUND, report(opened, tip, "page.html", finding="open"),
                    by="critic")
    fixed = work.commit("notes.txt", "the fix")
    fixes.fix(ROUND, f"B1.{FINDING}", [fixed], no_behaviour_change=True, by="planner")

    assert not seen(opened).look.owed


def test_a_fix_the_lead_marked_still_owes_a_look_when_it_changes_a_page(opened, repo):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")
    verdicts.record(ROUND, report(opened, tip, "page.html", finding="open"),
                    by="critic")
    fixed = work.commit("page.html", "<p>the label fixed</p>")
    fixes.fix(ROUND, f"B1.{FINDING}", [fixed], no_behaviour_change=True, by="planner")
    checking.check(ROUND, "B1", by="coder")

    assert seen(opened).look.owed
    assert verify_row(opened).state != steps.DONE
    assert finish_gates.VERIFIED in gates(opened)


def test_verdict_lists_each_page_the_stage_names_that_has_no_look(opened, repo):
    declare(opened, pages=("site", "site:about.html"))
    work = commission(repo)
    tip = work.commit("notes.txt", "no page file")

    with pytest.raises(Refused) as refused:
        verdicts.record(ROUND, report(opened, tip, "site", name="half"), by="critic")
    [unmet] = [one for one in refused.value.unmet if "[[look]]" in one.reason]
    assert unmet.reason.endswith("these still need one: site:about.html")

    verdicts.record(ROUND, report(opened, tip, "site", "site:about.html"), by="critic")
    assert not seen(opened).look.owed


def test_a_report_that_misses_a_named_page_is_no_last_look(opened, repo):
    declare(opened, pages=("site", "site:about.html"))
    work = commission(repo)
    tip = work.commit("notes.txt", "no page file")
    verdicts.record(ROUND, report(opened, tip, "site", verdict="fold-first",
                                  finding="open", name="partial"), by="critic")

    found = seen(opened).look
    assert found.owed and found.since != tip

    with pytest.raises(Refused, match="these still need one: site:about.html"):
        verdicts.record(ROUND, report(opened, tip, "site", finding="fixed", name="half"),
                        by="critic")

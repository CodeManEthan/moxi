"""`moxi publishing tag`: the gate at main's tip before the tag exists, an annotated tag
whose message is the CHANGELOG section only on a pass, and nothing pushed; and the same
verdict from `tag`, the push piece and `ci gate`."""

from __future__ import annotations

import re

import pytest
from conftest import fake_web, git, public_repo, release_files

from moxi_publishing import cli, release, tags


def head(repo, rev="HEAD"):
    return git(repo, "rev-parse", rev).stdout.strip()


def tags_here(repo):
    return git(repo, "tag", "--list").stdout.split()


def test_tag_makes_the_annotated_tag_at_mains_tip(released_repo, fake, remote):
    result = release.tag(str(released_repo), "proj-a", web=fake_web(fake))
    assert result.code == 0, result.lines
    assert "made proj-a-v0.1.0" in result.lines[-1]
    assert git(released_repo, "cat-file", "-t", "proj-a-v0.1.0").stdout.strip() == "tag"
    assert head(released_repo, "proj-a-v0.1.0^{commit}") == head(released_repo)
    message = git(released_repo, "tag", "-l", "--format=%(contents)", "proj-a-v0.1.0").stdout
    assert message.startswith("proj-a 0.1.0\n\n- First.\n\n### Fixed\n\n- A fix.")
    assert "Older" not in message
    assert git(remote, "tag", "--list").stdout == ""


def test_tag_reads_mains_tip_not_the_checkout(released_repo, fake):
    git(released_repo, "commit", "-q", "--allow-empty", "-m", "Local only")
    assert release.tag(str(released_repo), "proj-a", web=fake_web(fake)).code == 0
    assert head(released_repo, "proj-a-v0.1.0^{commit}") == head(released_repo, "HEAD^")


def test_tag_makes_nothing_when_the_gate_refuses(released_repo, fake):
    fake.runs.clear()
    result = release.tag(str(released_repo), "proj-a", web=fake_web(fake))
    assert result.code == 3
    assert any(line.startswith("check 3 (main and green): refused") for line in result.lines)
    assert "proj-a-v0.1.0 was not made" in result.lines
    assert tags_here(released_repo) == []


def test_tag_refuses_an_unknown_package_and_an_existing_tag(released_repo, fake):
    from moxi_publishing.flag import Failure

    with pytest.raises(Failure, match="no workspace member"):
        release.tag(str(released_repo), "proj-c", web=fake_web(fake))
    git(released_repo, "tag", "-a", "-m", "x", "proj-a-v0.1.0")
    with pytest.raises(Failure, match="exists already"):
        release.tag(str(released_repo), "proj-a", web=fake_web(fake))


def test_tag_wants_mains_tracking_ref(repo, fake):
    from moxi_publishing.flag import Failure

    with pytest.raises(Failure, match="fetch first"):
        release.tag(str(repo), "proj-a", web=fake_web(fake))


def red_and_excusable(repo, fake, *red, systems='["macos", "windows"]'):
    """`repo` with `excusable-systems = systems` on main, pushed, whose run at the tip has
    each job of `red` failed and the rest green."""
    with (repo / "pyproject.toml").open("a") as fh:
        fh.write(f"excusable-systems = {systems}\n")
    git(repo, "commit", "-q", "-am", "Excusable systems")
    git(repo, "push", "-q", "origin", "main")
    fake.full_jobs = [n for n in fake.full_jobs if n not in red]
    fake.green(head(repo))
    for job in red:
        fake.green(head(repo), job, "failure")


def tag_text(repo, name="proj-a-v0.1.0"):
    """The tag's message, as `git cat-file` gives it."""
    return git(repo, "cat-file", "tag", name).stdout.partition("\n\n")[2]


def test_tag_writes_each_excuse_after_the_changelog_section(released_repo, fake):
    red_and_excusable(released_repo, fake, "other (windows-latest)", "secrets-windows")
    result = release.tag(str(released_repo), "proj-a", web=fake_web(fake), excuses=[
        "secrets-windows=test_secret_store times out (https://example.test/issues/7)",
        "other (windows-latest)=test_launch is flaky"])
    assert result.code == 0, result.lines
    assert tag_text(released_repo).endswith(
        "- A fix.\n\nExcused: secrets-windows (test_secret_store times out "
        "(https://example.test/issues/7))\nExcused: other (windows-latest) (test_launch is "
        "flaky)\n")
    obj = head(released_repo, "refs/tags/proj-a-v0.1.0")
    again = tags.gate(tags.repo_git(str(released_repo)), "proj-a-v0.1.0",
                      where=tags.Where("refs/remotes/origin/main", "main", "operator/proj-a"),
                      tag_object=obj, web=fake_web(fake))
    assert again.passed, again.lines()
    assert again.excused == {
        "secrets-windows": "test_secret_store times out (https://example.test/issues/7)",
        "other (windows-latest)": "test_launch is flaky"}


def test_tag_makes_nothing_when_the_gate_would_refuse_an_excuse(released_repo, fake):
    red_and_excusable(released_repo, fake, "secrets-windows", systems='["macos"]')
    result = release.tag(str(released_repo), "proj-a", web=fake_web(fake),
                         excuses=["secrets-windows=flaky"])
    assert result.code == 3
    assert any("its excuse is refused: it ran on windows, and excusable-systems names macos"
               in line for line in result.lines), result.lines
    assert "proj-a-v0.1.0 was not made" in result.lines
    assert tags_here(released_repo) == []


def test_tag_makes_nothing_for_an_excuse_of_a_job_that_passed(released_repo, fake):
    red_and_excusable(released_repo, fake, "secrets-windows")
    result = release.tag(str(released_repo), "proj-a", web=fake_web(fake),
                         excuses=["secrets-windows=flaky", "other (windows-latest)=flaky"])
    assert result.code == 3
    assert "--excuse 'other (windows-latest)': it passed, so it needs no excuse" in \
        result.lines
    assert tags_here(released_repo) == []


@pytest.mark.parametrize("excuse, says, code", [
    ("secrets-windows", "is not JOB=REASON", 2),
    ("secrets-windows=", "the reason must be one line of text", 2),
    ("secrets-windows=  ", "the reason must be one line of text", 2),
    ("secrets-windows=a\nb", "the reason must be one line of text", 2),
    ("linux=flaky", "check-job is never excusable", 3),
    ("linux (rest)=flaky", "check-job is never excusable", 3),
    ("secrets=flaky", "no job of that exact name is in [tool.moxi-publishing] full-jobs", 3),
])
def test_tag_refuses_an_excuse_the_gate_could_never_take(released_repo, fake, excuse, says,
                                                         code):
    from moxi_publishing.flag import Failure

    red_and_excusable(released_repo, fake, "secrets-windows")
    with pytest.raises(Failure, match=re.escape(says)) as caught:
        release.tag(str(released_repo), "proj-a", web=fake_web(fake), excuses=[excuse])
    assert caught.value.code == code
    assert tags_here(released_repo) == []


def test_tag_refuses_a_job_excused_twice(released_repo, fake):
    from moxi_publishing.flag import Failure

    red_and_excusable(released_repo, fake, "secrets-windows")
    with pytest.raises(Failure, match="names 'secrets-windows' twice"):
        release.tag(str(released_repo), "proj-a", web=fake_web(fake),
                    excuses=["secrets-windows=a", "secrets-windows=b"])


def test_tag_refuses_excuses_a_changelog_line_starting_a_signature_would_cut_off(
        released_repo, fake):
    from moxi_publishing.flag import Failure

    path = released_repo / "packages/a/CHANGELOG.md"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "- A fix.\n", "- A fix.\n\n-----BEGIN PGP SIGNATURE----- is no longer misread.\n"),
        encoding="utf-8")
    red_and_excusable(released_repo, fake, "secrets-windows")
    with pytest.raises(Failure, match="starts as a signature does") as caught:
        release.tag(str(released_repo), "proj-a", web=fake_web(fake),
                    excuses=["secrets-windows=a timeout"])
    assert caught.value.code == 3
    assert tags_here(released_repo) == []


def test_the_cli_takes_each_excuse(released_repo, served, capsys):
    red_and_excusable(released_repo, served, "other (windows-latest)", "secrets-windows")
    assert cli.main(["tag", "proj-a", "--path", str(released_repo),
                     "--excuse", "other (windows-latest)=a flake",
                     "--excuse", "secrets-windows=a timeout"]) == 0, capsys.readouterr()
    assert tag_text(released_repo).endswith(
        "\n\nExcused: other (windows-latest) (a flake)\n"
        "Excused: secrets-windows (a timeout)\n")


def test_the_cli_runs_the_gate_against_the_served_fakes(released_repo, served, capsys):
    assert cli.main(["tag", "proj-a-extra", "--path", str(released_repo)]) == 0
    out = capsys.readouterr().out
    assert "check 7 (catalogue): ok" in out and "made proj-a-extra-v0.2.0" in out


# -- the same verdict in all three places ---------------------------------------------------

def push(repo, *args):
    return git(repo, "push", "-q", *args, check=False)


@pytest.mark.parametrize("case", ["ready", "not ready", "a full job red"])
def test_tag_push_and_ci_gate_agree(repo, names, remote, served, monkeypatch, case):
    fake = served
    ready = case == "ready"
    refused = {"not ready": "check 4 (ready): refused",
               "a full job red": "check 3 (main and green): refused"}.get(case)
    release_files(repo, not_ready=["proj-a"] if case == "not ready" else [])
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "The workspace")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "config", "moxi-publishing.github", "operator/proj-a")
    if case == "a full job red":
        fake.full_jobs = ["other (windows-latest)"]
        fake.green(head(repo), "secrets-windows", "failure")
    fake.green(head(repo))
    public_repo(repo, "publishing/push", sets=("main=main",))

    made = release.tag(str(repo), "proj-a")
    assert (made.code == 0) is ready, made.lines
    if not ready:
        assert any(refused in line for line in made.lines)
        git(repo, "tag", "-a", "-m", "proj-a 0.1.0", "proj-a-v0.1.0")
    done = push(repo, "origin", "proj-a-v0.1.0")
    assert (done.returncode == 0) is ready, done.stderr
    if not ready:
        assert refused in done.stderr
    monkeypatch.chdir(repo)
    gated = release.ci_gate(".", "proj-a-v0.1.0")
    assert (gated.code == 0) is ready, gated.lines
    assert [line.split(":")[1] for line in gated.lines if line.startswith("check")] == [
        line.split(":")[1] for line in made.lines if line.startswith("check")]
    if case == "a full job red":
        for lines in (made.lines, done.stderr.splitlines(), gated.lines):
            assert any("secrets-windows concluded failure" in line for line in lines), lines


def test_the_push_piece_refuses_a_release_shaped_tag_that_names_no_member(
        released_repo, names, served):
    public_repo(released_repo, "publishing/push", sets=("main=main",))
    git(released_repo, "tag", "-a", "-m", "x", "proj-c-v1.0")
    done = push(released_repo, "origin", "proj-c-v1.0")
    assert done.returncode != 0 and "names no member and version" in done.stderr


def test_a_release_tag_goes_alone_in_its_push(released_repo, names, served):
    public_repo(released_repo, "publishing/push", sets=("main=main",
                                                       "free-ref=refs/tags/docs/*"))
    for name in ("proj-a-v0.1.0", "proj-a-extra-v0.2.0"):
        git(released_repo, "tag", "-a", "-m", name, name)
    git(released_repo, "tag", "docs/one")
    for pair in (("proj-a-v0.1.0", "proj-a-extra-v0.2.0"), ("proj-a-v0.1.0", "docs/one")):
        done = push(released_repo, "origin", *pair)
        assert done.returncode != 0 and "the push creates 2 tags" in done.stderr, done.stderr
    for name in ("proj-a-v0.1.0", "proj-a-extra-v0.2.0", "docs/one"):
        done = push(released_repo, "origin", name)
        assert done.returncode == 0, done.stderr


def test_ci_notes_prints_the_section(released_repo, monkeypatch, capsys):
    git(released_repo, "tag", "-a", "-m", "x", "proj-a-v0.1.0")
    monkeypatch.chdir(released_repo)
    assert cli.main(["ci", "notes", "proj-a-v0.1.0"]) == 0
    assert capsys.readouterr().out == "- First.\n\n### Fixed\n\n- A fix.\n"
    assert cli.main(["ci", "notes", "proj-a-v9.9.9"]) == 2


def excused_tag(repo, fake):
    """`proj-a-v0.1.0` made at main's tip, `secrets-windows` failed there and excused."""
    red_and_excusable(repo, fake, "secrets-windows")
    made = release.tag(str(repo), "proj-a", web=fake_web(fake),
                       excuses=["secrets-windows=test_store times out"])
    assert made.code == 0, made.lines
    return made


def test_the_gate_notes_each_excused_job_and_its_reason(released_repo, fake):
    made = excused_tag(released_repo, fake)
    sha = head(released_repo)[:12]
    assert (f"note: ci.yml's secrets-windows at {sha}: failure, excused: test_store "
            "times out") in made.lines
    assert f"note: ci.yml's other (windows-latest) at {sha}: success" in made.lines


def test_ci_gate_lists_the_excused_jobs_in_the_step_summary(released_repo, fake,
                                                           monkeypatch, tmp_path):
    excused_tag(released_repo, fake)
    summary = tmp_path / "summary.md"
    summary.write_text("before\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    gated = release.ci_gate(str(released_repo), "proj-a-v0.1.0", github="operator/proj-a",
                            web=fake_web(fake))
    assert gated.code == 0, gated.lines
    assert summary.read_text(encoding="utf-8") == (
        "before\nproj-a-v0.1.0: 1 job(s) excused\n\n### Excused jobs\n\n"
        "- `secrets-windows`: test_store times out\n")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path))  # a directory
    gated = release.ci_gate(str(released_repo), "proj-a-v0.1.0", github="operator/proj-a",
                            web=fake_web(fake))
    assert gated.code == 0
    assert gated.lines[-1].startswith("note: the step summary can't be written: ")


def test_ci_gate_writes_no_summary_outside_github_actions_or_without_excuses(
        released_repo, fake, monkeypatch, tmp_path):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    excused_tag(released_repo, fake)
    gated = release.ci_gate(str(released_repo), "proj-a-v0.1.0", github="operator/proj-a",
                            web=fake_web(fake))
    assert gated.code == 0 and not any("summary" in line for line in gated.lines)
    git(released_repo, "tag", "-a", "-m", "proj-a-extra 0.2.0", "proj-a-extra-v0.2.0")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    fake.runs.clear()
    fake.full_jobs = ["other (windows-latest)", "secrets-windows"]
    fake.green(head(released_repo))
    gated = release.ci_gate(str(released_repo), "proj-a-extra-v0.2.0",
                            github="operator/proj-a", web=fake_web(fake))
    assert gated.code == 0, gated.lines
    assert not summary.exists()


def test_ci_notes_lists_the_excused_jobs_after_the_section(released_repo, served,
                                                          monkeypatch, capsys):
    excused_tag(released_repo, served)
    monkeypatch.chdir(released_repo)
    assert cli.main(["ci", "notes", "proj-a-v0.1.0", "--github", "operator/proj-a"]) == 0
    assert capsys.readouterr().out == (
        "- First.\n\n### Fixed\n\n- A fix.\n\n### Excused jobs\n\n"
        "- `secrets-windows`: test_store times out\n")


def rerun_green(fake, commit, job):
    """`job` of the run at `commit` passed on a rerun: its latest attempt is a success."""
    run = fake.runs[commit][0]
    run["jobs"] = [(name, "success" if name == job else c) for name, c in run["jobs"]]


def test_ci_notes_leaves_out_an_excuse_of_a_job_green_on_a_rerun(released_repo, fake):
    red_and_excusable(released_repo, fake, "other (windows-latest)", "secrets-windows")
    made = release.tag(str(released_repo), "proj-a", web=fake_web(fake), excuses=[
        "other (windows-latest)=a flake", "secrets-windows=a timeout"])
    assert made.code == 0, made.lines
    rerun_green(fake, head(released_repo), "other (windows-latest)")
    notes = release.ci_notes(str(released_repo), "proj-a-v0.1.0", web=fake_web(fake))
    assert notes.lines[-3:] == ["### Excused jobs", "", "- `secrets-windows`: a timeout"]
    assert not any("other (windows-latest)" in line for line in notes.lines)
    rerun_green(fake, head(released_repo), "secrets-windows")
    notes = release.ci_notes(str(released_repo), "proj-a-v0.1.0", web=fake_web(fake))
    assert notes.lines == ["- First.", "", "### Fixed", "", "- A fix."]


def test_ci_notes_reads_github_only_for_a_tag_that_excuses_a_job(released_repo, fake):
    git(released_repo, "tag", "-a", "-m", "x", "proj-a-v0.1.0")
    notes = release.ci_notes(str(released_repo), "proj-a-v0.1.0", web=fake_web(fake))
    assert notes.code == 0 and fake.asked == []


def test_ci_notes_refuses_when_the_gate_cant_read_the_run(released_repo, fake):
    from moxi_publishing.flag import Failure

    excused_tag(released_repo, fake)
    fake.broken.add("/repos/operator/proj-a/actions")
    with pytest.raises(Failure, match="excuses can't be checked") as caught:
        release.ci_notes(str(released_repo), "proj-a-v0.1.0", web=fake_web(fake))
    assert caught.value.code == 3


# -- release notes that fit GitHub's limit --------------------------------------------------

CUT = ("*These notes are cut to fit GitHub's limit on a release's text; the version's whole "
       "CHANGELOG section is in {}.*")
WHERE = "`packages/a/CHANGELOG.md` at `proj-a-v0.1.0`"
LINKED = f"[{WHERE}](https://github.com/operator/proj-a/blob/proj-a-v0.1.0/packages/a/CHANGELOG.md)"


def measure(lines):
    """`lines` as printed, in UTF-8 bytes, each line's end counted as a CRLF: never less
    than the characters or UTF-16 units GitHub might count."""
    text = "\n".join(lines) + "\n"
    return len(text.encode("utf-8")) + text.count("\n")


def limit(monkeypatch, budget):
    """Make `budget` what notes may measure, the room left as it is."""
    monkeypatch.setattr(release, "NOTES_LIMIT_CHARS", budget + release.NOTES_ROOM_CHARS)


def tag_section(repo, body, *, tag=True):
    """Commit `body` as the CHANGELOG section of proj-a 0.1.0, and tag it unless not
    `tag`."""
    text = (f"# Changelog\n\n## Unreleased\n\n## 0.1.0 (2026-01-05)\n\n{body}\n\n"
            "## 0.0.9 (2026-01-01)\n\n- Older.\n")
    (repo / "packages" / "a" / "CHANGELOG.md").write_bytes(text.encode("utf-8"))
    git(repo, "commit", "-q", "-am", "A long section")
    if tag:
        git(repo, "tag", "-a", "-m", "x", "proj-a-v0.1.0")


def notes_of(repo, fake, **kwargs):
    return release.ci_notes(str(repo), "proj-a-v0.1.0", web=fake_web(fake), **kwargs).lines


def test_ci_notes_prints_a_section_just_under_the_limit_whole(released_repo, fake):
    budget = release.NOTES_LIMIT_CHARS - release.NOTES_ROOM_CHARS
    assert 0 < budget < 125_000 == release.NOTES_LIMIT_CHARS
    lines = [f"- Entry {n}: " + "x" * 90 for n in range(budget // 112)]
    lines.append("- Last: ")
    lines[-1] += "z" * (budget - measure(lines))
    assert measure(lines) == budget
    tag_section(released_repo, "\n".join(lines))
    assert notes_of(released_repo, fake) == lines


def test_ci_notes_cuts_a_section_just_over_the_limit(released_repo, fake):
    budget = release.NOTES_LIMIT_CHARS - release.NOTES_ROOM_CHARS
    lines = [f"- Entry {n}: " + "x" * 90 for n in range(budget // 112)]
    lines.append("- Last: ")
    lines[-1] += "z" * (budget - measure(lines) + 1)
    tag_section(released_repo, "\n".join(lines))
    notes = notes_of(released_repo, fake)
    assert notes == [*lines[:-1], "", CUT.format(LINKED)]
    assert measure(notes) <= budget


BODY = """\
- First, with a nested bullet.
  - Nested, which goes with it,
    and its continuation.
- Second, with code:

  ```sh
  # not a heading
  - not an entry
  ```

### Fixed

- Third, """ + "and long " * 50


def test_ci_notes_cuts_between_whole_entries(released_repo, fake, monkeypatch):
    tag_section(released_repo, BODY)
    lines = BODY.split("\n")
    closing = ["", CUT.format(LINKED)]
    first, both = lines[:3], lines[:9]
    # Room for the first two entries: the subheading with nothing under it goes.
    limit(monkeypatch, measure(both + closing))
    assert notes_of(released_repo, fake) == both + closing
    # A line short: the second entry goes whole, code block and all. Its fenced lines
    # are neither a heading nor an entry, so no cut falls between them.
    for short in (1, measure(lines[7:9]), measure(lines[6:9])):
        limit(monkeypatch, measure(both + closing) - short)
        assert notes_of(released_repo, fake) == first + closing
    limit(monkeypatch, measure(lines) - 1)
    notes = notes_of(released_repo, fake)
    assert notes[-1] == closing[-1] and measure(notes) < measure(lines)
    limit(monkeypatch, measure(lines))
    assert notes_of(released_repo, fake) == lines


def test_ci_notes_cuts_one_long_entry_at_a_lines_end(released_repo, fake, monkeypatch):
    lines = ["- One entry of many lines:", *[f"  line {n}" for n in range(200)]]
    tag_section(released_repo, "\n".join(lines))
    closing = ["", CUT.format(LINKED)]
    limit(monkeypatch, measure(lines[:51] + closing))
    assert notes_of(released_repo, fake) == lines[:51] + closing
    # Inside a code fence, which is closed after the cut.
    fenced = ["### Changed", "", "- One entry of code:", "", "  ~~~~text",
              *[f"  line {n}" for n in range(200)], "  ~~~~", "", "- Another."]
    git(released_repo, "tag", "-d", "proj-a-v0.1.0")
    tag_section(released_repo, "\n".join(fenced))
    kept = fenced[:15]
    limit(monkeypatch, measure([*kept, "  ~~~~", *closing]))
    assert notes_of(released_repo, fake) == [*kept, "  ~~~~", *closing]


def test_ci_notes_cuts_one_long_line_inside_it(released_repo, fake, monkeypatch):
    line = "- " + "word " * 5000
    tag_section(released_repo, f"### Added\n\n{line}\n\n- Short.")
    budget = 3000
    limit(monkeypatch, budget)
    notes = notes_of(released_repo, fake)
    assert notes[:2] == ["### Added", ""]
    assert notes[2].endswith("…") and line.startswith(notes[2][:-1])
    assert notes[3:] == ["", CUT.format(LINKED)]
    assert budget - 2 <= measure(notes) <= budget


def test_ci_notes_counts_the_largest_measure_outside_ascii(released_repo, fake, monkeypatch):
    lines = [f"- Entrée {n}: " + "\U0001F600" * 40 + " é" for n in range(20)]
    tag_section(released_repo, "\n".join(lines))
    # The whole section's characters, and its UTF-16 units, would fit; its bytes would
    # not.
    text = "\n".join(lines) + "\n"
    units = len(text.encode("utf-16-le")) // 2
    budget = (units + measure(lines)) // 2
    assert len(text) < units < budget < measure(lines)
    limit(monkeypatch, budget)
    notes = notes_of(released_repo, fake)
    assert notes[-1] == CUT.format(LINKED)
    assert 1 < len(notes) - 2 < len(lines) and notes[:-2] == lines[:len(notes) - 2]
    assert measure(notes) <= budget
    # One line of characters outside the basic plane, cut between whole characters.
    git(released_repo, "tag", "-d", "proj-a-v0.1.0")
    tag_section(released_repo, "- " + "\U0001F600" * 2000)
    limit(monkeypatch, 1000)
    notes = notes_of(released_repo, fake)
    assert notes[0] == "- " + "\U0001F600" * ((1000 - measure(["- …", "", notes[-1]])) // 4) + "…"
    assert measure(notes) <= 1000


def test_ci_notes_keeps_the_excused_jobs_whole_after_a_cut(released_repo, fake, monkeypatch):
    lines = [f"- Entry {n}." for n in range(100)]
    tag_section(released_repo, "\n".join(lines), tag=False)
    excused_tag(released_repo, fake)
    excused = ["### Excused jobs", "", "- `secrets-windows`: test_store times out"]
    assert notes_of(released_repo, fake) == [*lines, "", *excused]
    closing = ["", CUT.format(LINKED)]
    limit(monkeypatch, measure([*lines[:10], *closing, "", *excused]))
    assert notes_of(released_repo, fake) == [*lines[:10], *closing, "", *excused]
    # Room for the excused jobs and the closing line only: the section goes whole.
    limit(monkeypatch, measure([CUT.format(LINKED), "", *excused]))
    assert notes_of(released_repo, fake) == [CUT.format(LINKED), "", *excused]


def test_ci_notes_cuts_excused_jobs_too_long_by_themselves(released_repo, fake, monkeypatch):
    red_and_excusable(released_repo, fake, "other (windows-latest)", "secrets-windows")
    made = release.tag(str(released_repo), "proj-a", web=fake_web(fake), excuses=[
        "other (windows-latest)=" + "a flake " * 100, "secrets-windows=" + "a timeout " * 100])
    assert made.code == 0, made.lines
    whole = notes_of(released_repo, fake)
    bullets = [line for line in whole if line.startswith("- `")]
    assert len(bullets) == 2 and whole[-4:-2] == ["### Excused jobs", ""]
    # The section goes whole, and the excused jobs are cut after a whole bullet.
    closing = ["", CUT.format(LINKED)]
    budget = measure(["### Excused jobs", "", bullets[0], *closing])
    limit(monkeypatch, budget)
    assert notes_of(released_repo, fake) == ["### Excused jobs", "", bullets[0], *closing]
    limit(monkeypatch, budget - 1)
    notes = notes_of(released_repo, fake)
    assert notes[-1] == CUT.format(LINKED) and measure(notes) <= budget - 1
    assert notes[2].endswith("…") and bullets[1] not in notes


def test_ci_notes_links_the_changelog_on_the_repo_it_learns_without_the_network(
        released_repo, fake, monkeypatch):
    tag_section(released_repo, "\n".join(f"- Entry {n}." for n in range(100)))
    limit(monkeypatch, 600)
    assert notes_of(released_repo, fake)[-1] == CUT.format(LINKED)
    assert notes_of(released_repo, fake, github="someone/elsewhere")[-1] == CUT.format(
        LINKED.replace("operator/proj-a", "someone/elsewhere"))
    git(released_repo, "config", "--unset", "moxi-publishing.github")
    assert notes_of(released_repo, fake)[-1] == CUT.format(WHERE)
    assert fake.asked == []


def test_the_cut_notes_link_quotes_the_tag_and_the_path():
    line = release._cut_note("o/r", "packages/a b/CHANGELOG.md", "a-b-v1.0+local")
    assert "(https://github.com/o/r/blob/a-b-v1.0%2Blocal/packages/a%20b/CHANGELOG.md)" in line
    assert "https://" not in release._cut_note("not a repo", "CHANGELOG.md", "a-v1")

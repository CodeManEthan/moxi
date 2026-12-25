"""`moxi publishing ci siblings`: the release test and the published-siblings check.

uv and the venv's interpreter are faked by a runner that records each call and answers
as a test sets; the site-packages check runs for real in its own pytest.
"""

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from conftest import fake_web, git, member_toml, write

from moxi_publishing import release, site_check
from moxi_publishing.flag import Failure

TAG = "proj-a-extra-v0.2.0"
LOCK = """version = 1

[[package]]
name = "pytest"
version = "8.3.1"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "pytest-timeout"
version = "2.3.1"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "pytest-xdist"
version = "3.6.1"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "proj-a"
version = "0.1.0"
source = { editable = "packages/a" }
"""


class Runner:
    """Answers uv and the venv's python as a test sets, recording every call."""

    def __init__(self, installed=None, suite=0, install=0, fence=0, build=0):
        self.calls = []
        self.installed = installed or {}
        self.suite = suite
        self.install = install
        self.fence = fence
        self.build = build

    def __call__(self, argv, *, cwd=None, env=None, capture=True, timeout_s):
        self.calls.append({"argv": list(argv), "cwd": cwd, "env": env, "capture": capture})
        code, out = 0, b""
        if argv[1] == "build":
            code = self.build
            if not code:  # the wheel of the member's version in the test's tree
                dist = argv[argv.index("--package") + 1]
                wheel(Path(argv[argv.index("--out-dir") + 1]), dist.replace("-", "_"),
                      TREE_VERSIONS[dist])
        elif argv[1:3] == ["pip", "install"]:
            code = self.fence if "--no-deps" in argv else self.install
        elif argv[1:3] == ["-I", "-c"]:
            out = json.dumps(self.installed).encode()
        elif argv[1:3] == ["-m", "pytest"]:
            plugin = Path(env["PYTHONPATH"]) / f"{release.SITE_CHECK}.py"
            self.calls[-1]["plugin"] = plugin.read_text()
            code = self.suite
        return subprocess.CompletedProcess(argv, code, out, b"it broke\n")

    def of(self, *head):
        return [c for c in self.calls if c["argv"][1:1 + len(head)] == list(head)]

    def resolves(self):
        """The installs that resolve the wheel, its siblings and the tools."""
        return [c for c in self.of("pip", "install") if "--no-deps" not in c["argv"]]

    def fences(self):
        """The installs of the test fence alone."""
        return [c for c in self.of("pip", "install") if "--no-deps" in c["argv"]]


def wheel(wheel_dir: Path, dist: str = "proj_a_extra", version: str = "0.2.0") -> Path:
    wheel_dir.mkdir(exist_ok=True)
    path = wheel_dir / f"{dist}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{dist}/__init__.py", "")
        archive.writestr("helper.py", "")
        archive.writestr(f"{dist}-{version}.dist-info/METADATA", "Name: x\n")
    return path


@pytest.fixture
def tagged(released_repo, fake, monkeypatch, tmp_path):
    """The release workspace with a dev group and a lock, `proj-a-extra` tagged, its wheel
    in an artifact directory, and uv found. The workspace holds the test fence's member,
    which the dev group names."""
    repo = released_repo
    root = repo / "pyproject.toml"
    root.write_text(root.read_text().replace('"packages/a-extra"]',
                                             '"packages/a-extra", "packages/moxi-dev"]'))
    write(repo, "packages/moxi-dev/pyproject.toml", member_toml("moxi-dev", "0.1.1"))
    toml = repo / "packages/a-extra/pyproject.toml"
    toml.write_text(toml.read_text() + '[dependency-groups]\ndev = ["pytest", "proj-a", '
                    '"pytest-timeout>=2", "moxi-dev", {include-group = "other"}]\n')
    write(repo, "uv.lock", LOCK)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Test tools")
    git(repo, "tag", "-a", TAG, "-m", "proj-a-extra 0.2.0")
    # The repository is read with the machine's own git.
    found = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: found(name, *a, **k)
                        if name == "git" else f"/fake/bin/{name}")
    monkeypatch.delenv("MOXI_PUBLISHING_PYPI_URL", raising=False)
    wheel(tmp_path / "dist")
    return repo, tmp_path / "dist"


def siblings(repo, artifact, fake, runner, **kw):
    return release.ci_siblings(str(repo), TAG, artifact=str(artifact), web=fake_web(fake),
                               run=runner, **kw)


def test_both_runs_install_only_the_wheel_its_siblings_and_pinned_tools(tagged, fake):
    repo, artifact = tagged
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner)
    assert result.code == 0, result.lines
    installs = runner.resolves()
    assert [c["argv"][c["argv"].index("--resolution") + 1] for c in installs] == [
        "highest", "lowest-direct"]
    wanted = installs[0]["argv"][installs[0]["argv"].index("highest") + 1:]
    uri = (artifact / "proj_a_extra-0.2.0-py3-none-any.whl").resolve().as_uri()
    # The fence's member is never resolved; the tools it runs beside are, at the lock's
    # versions, after the dev group's own.
    assert wanted == [f"proj-a-extra @ {uri}", "proj-a>=0.0.9", "pytest==8.3.1",
                      "pytest-timeout==2.3.1", "pytest-xdist==3.6.1"]
    assert len(runner.of("venv")) == 2
    assert "extra more: left out, no published proj-a>=0.9" in result.lines
    assert "highest: installed proj-a 0.0.9" in result.lines
    assert result.lines[-1] == "lowest-direct: the suite passed"


def test_the_fence_is_installed_alone_without_its_requirements_after_each_resolution(
        tagged, fake):
    repo, artifact = tagged
    fake.publish("proj-a", "0.1.0")
    runner = Runner({"proj-a": ["0.1.0", []],
                     "other-lib": ["1.4", ["proj-a>=0.1"]]})
    result = siblings(repo, artifact, fake, runner)
    assert result.code == 0, result.lines
    steps = [("venv" if c["argv"][1] == "venv" else "fence" if "--no-deps" in c["argv"]
              else "resolve" if c["argv"][1] == "pip" else c["argv"][2]) for c in runner.calls]
    assert steps == ["venv", "resolve", "-c", "fence", "pytest"] * 2
    for call in runner.fences():
        argv = call["argv"]
        flag, source = argv[argv.index("--no-deps"):]
        assert (flag, Path(source)) == ("--no-deps", repo / "packages/moxi-dev")
        assert "--resolution" not in argv
    # The floor report reads the venv before the fence is in it.
    assert any(line.startswith("floor raised: proj-a 0.0.9") for line in result.lines)


def test_a_dev_group_without_the_fence_installs_neither_it_nor_its_tools(tagged, fake):
    repo, artifact = tagged
    toml = repo / "packages/a-extra/pyproject.toml"
    toml.write_text(toml.read_text().replace(' "moxi-dev",', ""))
    git(repo, "commit", "-q", "-am", "No fence")
    git(repo, "tag", "-f", "-a", TAG, "-m", "again")
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 0, result.lines
    assert runner.fences() == []
    assert "pytest-xdist==3.6.1" not in runner.resolves()[0]["argv"]


def test_a_failed_fence_install_fails_the_run_before_the_suite(tagged, fake):
    repo, artifact = tagged
    runner = Runner({"proj-a": ["0.0.9", []]}, fence=2)
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 1
    assert result.lines[-1] == ("highest: the test fence (moxi-dev) can't be installed: "
                                "it broke")
    assert runner.of("-m", "pytest") == []


def test_a_tool_the_fence_runs_beside_missing_from_the_lock_fails(tagged, fake):
    repo, artifact = tagged
    (repo / "uv.lock").write_text(LOCK.split("[[package]]\nname = \"pytest-xdist\"")[0])
    git(repo, "commit", "-q", "-am", "Drop a pin")
    git(repo, "tag", "-f", "-a", TAG, "-m", "again")
    with pytest.raises(Failure) as caught:
        siblings(repo, artifact, fake, Runner())
    assert caught.value.text == ("pytest-xdist, which the test fence (moxi-dev) runs beside, "
                                 "is not in uv.lock")


def test_an_extra_whose_siblings_are_published_is_installed(tagged, fake):
    repo, artifact = tagged
    fake.publish("proj-a", "0.9.1")
    runner = Runner({"proj-a": ["0.9.1", []]})
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 0, result.lines
    argv = runner.of("pip", "install")[0]["argv"]
    assert any(a.startswith("proj-a-extra[more] @ file:") for a in argv)
    assert "proj-a>=0.9" in argv
    assert "extra more: installed" in result.lines


def test_a_required_sibling_with_no_published_version_refuses_before_any_install(
        tagged, fake):
    repo, artifact = tagged
    fake.index.clear()
    runner = Runner()
    result = siblings(repo, artifact, fake, runner)
    assert result.code == 3
    assert result.lines[-1] == ("no published version admits proj-a>=0.0.9, which "
                                "proj-a-extra requires; release those first")
    assert runner.calls == []


def test_a_floor_the_resolver_raised_is_reported_with_what_raised_it(tagged, fake):
    repo, artifact = tagged
    fake.publish("proj-a", "0.1.0")
    runner = Runner({"proj-a": ["0.1.0", []],
                     "other-lib": ["1.4", ["proj-a>=0.1", "colour; extra == 'x'"]]})
    result = siblings(repo, artifact, fake, runner, resolution="lowest-direct")
    assert result.code == 0
    assert ("floor raised: proj-a 0.0.9 is the lowest published version >=0.0.9 admits; "
            "0.1.0 was installed, raised by other-lib 1.4 (proj-a>=0.1)") in result.lines


def test_the_suite_runs_in_the_package_with_the_site_check_loaded(tagged, fake):
    repo, artifact = tagged
    runner = Runner({"proj-a": ["0.0.9", []]}, suite=1)
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 1
    assert result.lines[-1] == "highest: the suite failed (exit 1)"
    (call,) = runner.of("-m", "pytest")
    assert call["argv"][3:] == ["-p", release.SITE_CHECK, "-p", "no:cacheprovider"]
    assert Path(call["cwd"]) == repo / "packages/a-extra"
    assert call["capture"] is False
    assert call["env"][site_check.NAMES_ENV] == "helper,proj_a_extra"
    assert call["env"]["PYTHONSAFEPATH"] == "1"
    assert call["plugin"] == Path(site_check.__file__).read_text()


def test_the_suite_holds_every_timed_test_at_both_resolutions(tagged, fake, monkeypatch):
    # The fence deselects every `timed` test under `hold`, after the package's own `-m`,
    # as the land check's parallel pass does; timing bounds run only in `moxi-dev timed`.
    repo, artifact = tagged
    monkeypatch.delenv("MOXI_TEST_TIMED", raising=False)
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner)
    assert result.code == 0, result.lines
    suites = runner.of("-m", "pytest")
    assert len(suites) == 2
    assert [call["env"]["MOXI_TEST_TIMED"] for call in suites] == ["hold", "hold"]


def test_the_hold_overrides_a_timed_mode_the_job_set(tagged, fake, monkeypatch):
    repo, artifact = tagged
    monkeypatch.setenv("MOXI_TEST_TIMED", "only")
    runner = Runner({"proj-a": ["0.0.9", []]})
    siblings(repo, artifact, fake, runner, resolution="lowest-direct")
    (call,) = runner.of("-m", "pytest")
    assert call["env"]["MOXI_TEST_TIMED"] == "hold"


def test_a_failed_install_fails_the_run(tagged, fake):
    repo, artifact = tagged
    result = siblings(repo, artifact, fake, Runner(install=2), resolution="highest")
    assert result.code == 1
    assert result.lines[-1] == "highest: the install failed: it broke"


def test_an_index_from_the_env_is_installed_from(tagged, fake, monkeypatch):
    repo, artifact = tagged
    monkeypatch.setenv("MOXI_PUBLISHING_PYPI_URL", "http://index.example.test/")
    runner = Runner({"proj-a": ["0.0.9", []]})
    siblings(repo, artifact, fake, runner, resolution="highest")
    for call in runner.of("pip", "install"):
        argv = call["argv"]
        assert argv[argv.index("--default-index") + 1] == "http://index.example.test/simple"


def test_no_wheel_of_the_version_is_a_usage_error(tagged, fake, tmp_path):
    repo, _ = tagged
    other = tmp_path / "other"
    wheel(other, version="0.1.9")
    with pytest.raises(Failure) as caught:
        siblings(repo, other, fake, Runner())
    assert caught.value.code == 2
    assert "holds 0 wheel(s) of proj-a-extra 0.2.0" in caught.value.text


def test_a_test_tool_missing_from_the_lock_fails(tagged, fake):
    repo, artifact = tagged
    (repo / "uv.lock").write_text(LOCK.split("[[package]]\nname = \"pytest-timeout\"")[0])
    git(repo, "commit", "-q", "-am", "Drop a pin")
    git(repo, "tag", "-f", "-a", TAG, "-m", "again")
    with pytest.raises(Failure) as caught:
        siblings(repo, artifact, fake, Runner())
    assert "pytest-timeout, in packages/a-extra/pyproject.toml's dev group, is not in " \
           "uv.lock" in caught.value.text


def test_the_cli_wants_the_artifact(capsys):
    from moxi_publishing import cli

    with pytest.raises(SystemExit) as caught:
        cli.main(["ci", "siblings", TAG])
    assert caught.value.code == 2


# -- siblings built from the tagged tree ----------------------------------------------------

#: The members the tree tests add, at versions the index lacks; proj-d is not ready.
TREE_VERSIONS = {"proj-b": "0.3.0", "proj-c": "0.4.0", "proj-d": "0.5.0"}


def tree(repo, extras, *, deps=(), b_deps=(), b_extras=None):
    """Add proj-b, proj-c and proj-d (on `not-ready`) to the tagged workspace, give
    proj-a-extra `extras` ({name: requirements}) and `deps` beside its own, and tag it
    again."""
    root = repo / "pyproject.toml"
    root.write_text(root.read_text()
                    .replace('"packages/moxi-dev"]', '"packages/moxi-dev", "packages/b", '
                             '"packages/c", "packages/d"]')
                    .replace("not-ready = []", 'not-ready = ["proj-d"]'))
    write(repo, "packages/b/pyproject.toml",
          member_toml("proj-b", TREE_VERSIONS["proj-b"], b_deps, b_extras))
    write(repo, "packages/c/pyproject.toml", member_toml("proj-c", TREE_VERSIONS["proj-c"]))
    write(repo, "packages/d/pyproject.toml", member_toml("proj-d", TREE_VERSIONS["proj-d"]))
    toml = repo / "packages/a-extra/pyproject.toml"
    text = toml.read_text().replace('dependencies = ["proj-a>=0.0.9"]',
                                    f"dependencies = {json.dumps(['proj-a>=0.0.9', *deps])}")
    toml.write_text(text.replace('more = ["proj-a>=0.9"]\n', 'more = ["proj-a>=0.9"]\n' + "".join(
        f"{name} = {json.dumps(reqs)}\n" for name, reqs in extras.items())))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Siblings in the tree")
    git(repo, "tag", "-f", "-a", TAG, "-m", "again")


def tree_wheel(call, dist: str) -> str:
    """The argument of install `call` that names `dist` by a wheel, or None."""
    return next((a for a in call["argv"] if a.split(" @ ")[0].split("[")[0] == dist
                 and " @ " in a), None)


def test_an_extra_whose_ready_sibling_the_index_lacks_is_built_from_the_tree(tagged, fake):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b>=0.3,<0.4"]})
    before = sorted(os.listdir(artifact))
    runner = Runner({"proj-a": ["0.0.9", []], "proj-b": ["0.3.0", []]})
    result = siblings(repo, artifact, fake, runner)
    assert result.code == 0, result.lines
    (build,) = runner.of("build")
    out_dir = Path(build["argv"][build["argv"].index("--out-dir") + 1])
    assert build["argv"][1:] == ["build", "--quiet", "--package", "proj-b",
                                 "--out-dir", str(out_dir)]
    assert Path(build["cwd"]) == repo
    # Its own temporary folder, gone after the run, and nothing new in the artifact.
    assert not out_dir.exists()
    assert Path(artifact).resolve() not in out_dir.resolve().parents
    assert sorted(os.listdir(artifact)) == before
    uri = (out_dir / "proj_b-0.3.0-py3-none-any.whl").resolve().as_uri()
    installs = runner.resolves()
    assert len(installs) == 2
    for call in installs:
        assert tree_wheel(call, "proj-b") == f"proj-b @ {uri}"
        assert not any(a.startswith("proj-b>") for a in call["argv"])
        assert any(a.startswith("proj-a-extra[bee] @ file:") for a in call["argv"])
    assert "extra bee: installed, with proj-b 0.3.0 from the tagged tree" in result.lines
    assert "built from the tagged tree: proj-b 0.3.0" in result.lines
    assert "highest: installed from the tagged tree: proj-b 0.3.0" in result.lines
    assert "lowest-direct: installed from the tagged tree: proj-b 0.3.0" in result.lines
    # The floor report reads only the siblings the index serves.
    assert not any(line.startswith("floor raised: proj-b") for line in result.lines)


def test_a_tree_sibling_is_built_with_the_trees_build_constraints(tagged, fake):
    repo, artifact = tagged
    write(repo, release.BUILD_CONSTRAINTS, "hatchling==1.27.0 --hash=sha256:" + "0" * 64 + "\n")
    tree(repo, {"bee": ["proj-b>=0.3,<0.4"]})
    runner = Runner({"proj-a": ["0.0.9", []], "proj-b": ["0.3.0", []]})
    assert siblings(repo, artifact, fake, runner).code == 0
    (build,) = runner.of("build")
    flag, pins, hashes = build["argv"][-3:]
    assert (flag, hashes) == ("--build-constraints", "--require-hashes")
    assert Path(pins) == repo / ".github" / "build-constraints.txt"


def test_a_tree_siblings_required_member_the_index_lacks_is_built_too(tagged, fake):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b>=0.3"]}, b_deps=["proj-c>=0.4", "proj-a>=0.0.9"])
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 0, result.lines
    assert [c["argv"][c["argv"].index("--package") + 1] for c in runner.of("build")] == [
        "proj-b", "proj-c"]
    (install,) = runner.resolves()
    assert tree_wheel(install, "proj-b") and tree_wheel(install, "proj-c")
    # proj-a, which the index admits, is left to the resolver, never built.
    assert tree_wheel(install, "proj-a") is None
    assert ("extra bee: installed, with proj-b 0.3.0, proj-c 0.4.0 from the tagged tree"
            in result.lines)


def test_an_extra_named_on_a_tree_sibling_takes_what_that_extra_requires(tagged, fake):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b[x]>=0.3"]}, b_extras={"x": ["proj-c>=0.4"]})
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner, resolution="lowest-direct")
    assert result.code == 0, result.lines
    (install,) = runner.resolves()
    assert tree_wheel(install, "proj-b").startswith("proj-b[x] @ file:")
    assert tree_wheel(install, "proj-c").startswith("proj-c @ file:")


def test_a_tree_sibling_serves_its_own_extras_though_the_index_has_a_placeholder(
        tagged, fake):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b[x]>=0.3"]},
         b_extras={"x": ["proj-b[y]"], "y": ["proj-c>=0.4"]})
    fake.publish("proj-b", "0.0.0")
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 0, result.lines
    (install,) = runner.resolves()
    assert tree_wheel(install, "proj-b").startswith("proj-b[x,y] @ file:")
    assert tree_wheel(install, "proj-c").startswith("proj-c @ file:")


def test_a_tree_siblings_member_that_is_not_ready_leaves_the_extra_out(tagged, fake):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b>=0.3"]}, b_deps=["proj-d>=0.5"])
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 0, result.lines
    assert ("extra bee: left out, no published proj-d>=0.5, which proj-b from the tagged "
            "tree requires") in result.lines
    assert runner.of("build") == []
    assert tree_wheel(runner.resolves()[0], "proj-b") is None


def test_a_not_ready_extra_sibling_is_still_left_out_and_reported(tagged, fake):
    repo, artifact = tagged
    tree(repo, {"dee": ["proj-d>=0.5"]})
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 0, result.lines
    assert "extra dee: left out, no published proj-d>=0.5" in result.lines
    assert runner.of("build") == []
    assert not any("proj-d" in a for a in runner.resolves()[0]["argv"])


def test_a_sibling_the_index_admits_comes_from_the_index_though_the_tree_is_newer(
        tagged, fake):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b>=0.2"]})
    fake.publish("proj-b", "0.2.5")
    runner = Runner({"proj-a": ["0.0.9", []], "proj-b": ["0.2.5", []]})
    result = siblings(repo, artifact, fake, runner)
    assert result.code == 0, result.lines
    assert runner.of("build") == []
    for call in runner.resolves():
        assert "proj-b>=0.2" in call["argv"]
        assert tree_wheel(call, "proj-b") is None
    assert "extra bee: installed" in result.lines
    assert not any("tagged tree" in line for line in result.lines)


def test_a_required_member_the_index_lacks_still_refuses_though_ready(tagged, fake):
    repo, artifact = tagged
    tree(repo, {}, deps=["proj-b>=0.3"])
    runner = Runner()
    result = siblings(repo, artifact, fake, runner)
    assert result.code == 3
    assert result.lines[-1] == ("no published version admits proj-b>=0.3, which "
                                "proj-a-extra requires; release those first")
    assert runner.calls == []


def test_an_extra_naming_the_package_itself_installs_its_wheel_with_those_extras(
        tagged, fake):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b>=0.3"], "every": ["proj-a-extra[bee]"]})
    runner = Runner({"proj-a": ["0.0.9", []]})
    result = siblings(repo, artifact, fake, runner, resolution="highest")
    assert result.code == 0, result.lines
    (install,) = runner.resolves()
    assert any(a.startswith("proj-a-extra[bee,every] @ file:") for a in install["argv"])
    assert "extra every: installed, with proj-b 0.3.0 from the tagged tree" in result.lines
    assert len(runner.of("build")) == 1


def test_a_failed_build_fails_the_run_before_any_venv(tagged, fake):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b>=0.3"]})
    runner = Runner(build=1)
    result = siblings(repo, artifact, fake, runner)
    assert result.code == 1
    assert result.lines[-1] == "proj-b 0.3.0 can't be built from the tagged tree: it broke"
    assert runner.of("venv") == []


def test_the_siblings_built_go_in_the_step_summary(tagged, fake, monkeypatch, tmp_path):
    repo, artifact = tagged
    tree(repo, {"bee": ["proj-b>=0.3"]}, b_deps=["proj-c>=0.4"])
    summary = tmp_path / "summary.md"
    summary.write_text("before\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    result = siblings(repo, artifact, fake, Runner({"proj-a": ["0.0.9", []]}),
                      resolution="highest")
    assert result.code == 0, result.lines
    assert summary.read_text(encoding="utf-8") == (
        f"before\n{TAG}: 2 sibling(s) built from the tagged tree\n\n"
        "### Siblings tested from the tagged tree\n\n- `proj-b` 0.3.0\n- `proj-c` 0.4.0\n")


def test_no_summary_without_a_sibling_from_the_tree(tagged, fake, monkeypatch, tmp_path):
    repo, artifact = tagged
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    result = siblings(repo, artifact, fake, Runner({"proj-a": ["0.0.9", []]}),
                      resolution="highest")
    assert result.code == 0, result.lines
    assert not summary.exists()


def test_ci_notes_lists_the_siblings_built_from_the_tree(tagged, fake):
    repo, _ = tagged
    tree(repo, {"bee": ["proj-b>=0.3"], "dee": ["proj-d>=0.5"]}, b_deps=["proj-c>=0.4"])
    notes = release.ci_notes(str(repo), TAG, web=fake_web(fake))
    assert notes.lines == ["- Extra.", "", "### Siblings tested from the tagged tree", "",
                           "- `proj-b` 0.3.0", "- `proj-c` 0.4.0"]
    assert not any(path.startswith("/repos/") for path in fake.asked)


def test_ci_notes_keeps_the_siblings_built_from_the_tree_whole_after_a_cut(
        tagged, fake, monkeypatch):
    repo, _ = tagged
    entries = [f"- Extra {n}." for n in range(200)]
    write(repo, "packages/a-extra/CHANGELOG.md",
          "## 0.2.0 (2026-01-06)\n\n" + "\n".join(entries) + "\n")
    tree(repo, {"bee": ["proj-b>=0.3"]}, b_deps=["proj-c>=0.4"])
    monkeypatch.setattr(release, "NOTES_LIMIT_CHARS", release.NOTES_ROOM_CHARS + 1000)
    lines = release.ci_notes(str(repo), TAG, web=fake_web(fake)).lines
    cut = next(n for n, line in enumerate(lines) if line.startswith("*These notes are cut"))
    assert 1 < cut and lines[:cut] == [*entries[:cut - 1], ""]
    assert ("(https://github.com/operator/proj-a/blob/proj-a-extra-v0.2.0/packages/a-extra/"
            "CHANGELOG.md)") in lines[cut]
    assert lines[cut + 1:] == ["", "### Siblings tested from the tagged tree", "",
                               "- `proj-b` 0.3.0", "- `proj-c` 0.4.0"]
    text = "\n".join(lines) + "\n"
    assert len(text.encode("utf-8")) + text.count("\n") <= 1000


def test_the_gate_notes_an_extra_the_release_tests_build_from_the_tree(tagged, fake):
    from moxi_publishing import tags

    repo, _ = tagged
    tree(repo, {"bee": ["proj-b>=0.3"], "dee": ["proj-d>=0.5"]})
    run = tags.repo_git(str(repo))
    ws = tags.workspace(run, git(repo, "rev-parse", "HEAD").stdout.strip())
    verdict = tags.Verdict(TAG)
    passed, _said = tags._siblings(ws=ws, member=ws.members["proj-a-extra"],
                                   version="0.2.0", web=fake_web(fake), verdict=verdict)
    assert passed
    assert verdict.notes == [
        "extra dee: no published proj-d>=0.5; it is left out of the release tests",
        "extra more: no published proj-a>=0.9; it is left out of the release tests",
        "extra bee: the release tests build proj-b 0.3.0 from the tagged tree"]


# -- siblings built from the tree, with the real uv --------------------------------------

#: A build backend each throwaway member carries in its own folder, so uv builds it
#: offline: its sdist holds the member's two files, its wheel one empty package named
#: after it, with the metadata its pyproject.toml gives.
BACKEND = """import base64, hashlib, io, os, tarfile, tomllib, zipfile

def _project():
    with open("pyproject.toml", "rb") as fh:
        return tomllib.load(fh)["project"]

def _metadata(p):
    lines = ["Metadata-Version: 2.1", "Name: " + p["name"], "Version: " + p["version"]]
    lines += ["Requires-Dist: " + r for r in p.get("dependencies", [])]
    for extra, reqs in p.get("optional-dependencies", {}).items():
        lines.append("Provides-Extra: " + extra)
        lines += ["Requires-Dist: %s; extra == '%s'" % (r, extra) for r in reqs]
    return "\\n".join(lines) + "\\n"

def _stem(p):
    return p["name"].replace("-", "_") + "-" + p["version"]

def build_sdist(sdist_directory, config_settings=None):
    p = _project()
    name = _stem(p) + ".tar.gz"
    with tarfile.open(os.path.join(sdist_directory, name), "w:gz") as tar:
        for each in ("pyproject.toml", "lone_backend.py"):
            tar.add(each, arcname=_stem(p) + "/" + each)
        data = _metadata(p).encode()
        info = tarfile.TarInfo(_stem(p) + "/PKG-INFO")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return name

def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    p = _project()
    info = _stem(p) + ".dist-info/"
    files = {p["name"].replace("-", "_") + "/__init__.py": b"",
             info + "METADATA": _metadata(p).encode(),
             info + "WHEEL": b"Wheel-Version: 1.0\\nGenerator: lone\\nRoot-Is-Purelib: true\\n"
                             b"Tag: py3-none-any\\n"}
    record = ""
    for path, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
        record += "%s,sha256=%s,%d\\n" % (path, digest.decode(), len(data))
    files[info + "RECORD"] = (record + info + "RECORD,,\\n").encode()
    name = _stem(p) + "-py3-none-any.whl"
    with zipfile.ZipFile(os.path.join(wheel_directory, name), "w") as archive:
        for path, data in files.items():
            archive.writestr(path, data)
    return name
"""


def lone_member(root: Path, member_dir: str, name: str, version: str, deps=(), extras=None):
    text = member_toml(name, version, deps, extras) + (
        '[build-system]\nrequires = []\nbuild-backend = "lone_backend"\n'
        'backend-path = ["."]\n')
    write(root, f"packages/{member_dir}/pyproject.toml", text)
    write(root, f"packages/{member_dir}/lone_backend.py", BACKEND)


@pytest.mark.parametrize("named", ["plain", "extras"])
def test_real_uv_installs_siblings_built_from_the_tree_at_both_resolutions(
        tmp_path, gitenv, fake, monkeypatch, uv_env, named):
    # lone-top's extra names lone-side, which the index lacks; lone-side needs lone-base,
    # in its dependencies (plain) or in the extra named on it (extras).
    import shutil

    if shutil.which("uv") is None:
        pytest.skip("uv is not on PATH")
    for key, value in uv_env.items():
        if key.startswith("UV_"):
            monkeypatch.setenv(key, value)
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.delenv("MOXI_PUBLISHING_PYPI_URL", raising=False)
    root = tmp_path / "lone"
    write(root, "pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/*"]\n\n'
                                  '[tool.moxi-publishing]\nnot-ready = []\n')
    side = "lone-side>=0.2" if named == "plain" else "lone-side[more]>=0.2"
    lone_member(root, "top", "lone-top", "0.1.0", extras={"side": [side]})
    if named == "plain":
        lone_member(root, "side", "lone-side", "0.2.0", deps=["lone-base>=0.3"])
    else:
        lone_member(root, "side", "lone-side", "0.2.0", extras={"more": ["lone-base>=0.3"]})
    lone_member(root, "base", "lone-base", "0.3.0")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "Three members")
    git(root, "tag", "-a", "lone-top-v0.1.0", "-m", "lone-top 0.1.0")
    artifact = tmp_path / "dist"
    done = subprocess.run(["uv", "build", "--quiet", "--package", "lone-top",
                           "--out-dir", str(artifact)], cwd=root, capture_output=True,
                          text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    before = sorted(os.listdir(artifact))

    seen = {}

    def run(argv, **kw):
        if argv[1:3] == ["-m", "pytest"]:  # no test tools here: the install is the proof
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        done = release._default_run(argv, **kw)
        if argv[1:3] == ["-I", "-c"]:
            seen[len(seen)] = json.loads(done.stdout)
        return done

    result = release.ci_siblings(str(root), "lone-top-v0.1.0", artifact=str(artifact),
                                 web=fake_web(fake), run=run)
    assert result.code == 0, result.lines
    assert "built from the tagged tree: lone-base 0.3.0, lone-side 0.2.0" in result.lines
    for resolution in release.RESOLUTIONS:
        assert (f"{resolution}: installed from the tagged tree: lone-base 0.3.0, "
                "lone-side 0.2.0") in result.lines
    assert len(seen) == 2
    for installed in seen.values():
        assert {k: v[0] for k, v in installed.items() if k.startswith("lone")} == {
            "lone-top": "0.1.0", "lone-side": "0.2.0", "lone-base": "0.3.0"}
    assert sorted(os.listdir(artifact)) == before


# -- the site-packages check, for real ------------------------------------------------------

def test_outside_names_a_module_imported_from_elsewhere(tmp_path, monkeypatch):
    (tmp_path / "pkg_here").mkdir()
    (tmp_path / "pkg_here" / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    found = site_check.outside(["pkg_here", "pluggy", "no_such_pkg"], site_check.site_roots())
    where = os.path.realpath(tmp_path / "pkg_here" / "__init__.py")
    assert found[0] == f"pkg_here imports from {where}, not the installed wheel"
    assert found[1].startswith("no_such_pkg can't be imported")
    assert len(found) == 2


#: A sibling's conftest: none, or one that loads the test kit, whose clear at the run's
#: start keeps the variables a plugin lists in its RUN_INPUT_ENV.
KIT_CONFTEST = 'pytest_plugins = ["moxi_dev.testing"]\n'


def test_the_plugin_declares_the_variable_the_siblings_run_sets_for_it():
    assert site_check.RUN_INPUT_ENV == (site_check.NAMES_ENV,)


@pytest.mark.parametrize("conftest", ["", KIT_CONFTEST], ids=["bare", "kit"])
@pytest.mark.parametrize(("names", "code"), [("pkg_here", 1), ("pluggy", 0)])
def test_the_plugin_stops_a_run_that_imports_the_checkout(tmp_path, names, code, conftest):
    (tmp_path / "pkg_here").mkdir()
    (tmp_path / "pkg_here" / "__init__.py").write_text("")
    (tmp_path / "conftest.py").write_text(conftest)
    (tmp_path / "test_one.py").write_text("def test_one():\n    pass\n")
    env = {**os.environ, site_check.NAMES_ENV: names}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "moxi_publishing.site_check",
         "-p", "no:cacheprovider", str(tmp_path)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == code, done.stdout + done.stderr
    if code:
        assert "pkg_here imports from" in done.stdout + done.stderr
        assert "1 passed" not in done.stdout

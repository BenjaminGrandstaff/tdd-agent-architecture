"""Tests the deterministic steps on the level 2 case (Python, no unit tests at the start),
with no model. Needs podman and the tdd-python image (images/python)."""
import shutil
from pathlib import Path

import pytest

from pipeline import checks, repo, replay
from pipeline.__main__ import replay_case
from pipeline.core import Run, StepError

CASE = Path(__file__).resolve().parent.parent / "cases" / "level-2"
GOOD = CASE / "replay"
BAD = CASE / "bad"


@pytest.fixture(scope="module")
def baseline_run(tmp_path_factory):
    run = Run(tmp_path_factory.mktemp("base") / "run")
    repo.intake(run, CASE)
    repo.repo_map(run)
    repo.baseline(run)
    replay.copy_step(run, GOOD, "04-criteria.json", "criteria")
    replay.copy_step(run, GOOD, "06-test-plan.json", "test-plan")
    return run


@pytest.fixture
def run(baseline_run, tmp_path):
    shutil.copytree(baseline_run.path, tmp_path / "run", symlinks=True)
    return Run(tmp_path / "run")


def test_bootstraps_pytest(baseline_run):
    m = baseline_run.read("02-repo-map.json")
    assert m["framework"] == "pytest" and m["test_dir"] == "tests/unit"
    assert m["bootstrap"] == ["tests/unit/conftest.py", "tests/unit/test_setup.py"]
    assert m["source_files"] == ["jenkins-job"]
    assert "test: add a pytest setup (bootstrap)" in baseline_run.git("log", "-1", "--format=%s")
    assert baseline_run.read("03-baseline.json")["verdict"]["accepted"]


def test_whole_case_passes(tmp_path):
    result = replay_case(Run(tmp_path / "run"), CASE)
    assert result["passed"], result


def test_missing_command_counts_as_planned_failure(run):
    replay.apply_edit(run, GOOD / "red" / "lists-jobs-sorted.patch")
    checks.check_red(run, "lists-jobs-sorted")
    assert "list does not exist yet" in run.read("07-red/lists-jobs-sorted.json")["verdict"]["reason"]


@pytest.mark.parametrize("patch, kind", [("red-syntax", "syntax"), ("red-import-error", "import")])
def test_red_rejects_wrong_failure(run, patch, kind):
    replay.apply_edit(run, BAD / f"{patch}.patch")
    with pytest.raises(StepError, match=rf"wrong reason \({kind}\)"):
        checks.check_red(run, "lists-jobs-sorted")


def test_new_test_file_is_a_test_file(run):
    assert checks.is_test_file(run, "tests/unit/test_jenkins_job.py")
    assert not checks.is_test_file(run, "jenkins-job")
    assert checks.target_for(run, "tests/unit/test_jenkins_job.py") == "tests/unit/test_jenkins_job.py"

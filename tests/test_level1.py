"""Tests the deterministic steps on the level 1 case, with no model.
Needs podman and the tdd-cpp image (images/cpp). Run: python -m pytest tests"""
import shutil
from pathlib import Path

import pytest

from pipeline import checks, repo, replay
from pipeline.__main__ import replay_case
from pipeline.core import Run, StepError

CASE = Path(__file__).resolve().parent.parent / "cases" / "level-1"
BAD = CASE / "bad"
GOOD = CASE / "replay"


@pytest.fixture(scope="module")
def baseline_run(tmp_path_factory):
    """A run through steps 1-3 and the replayed plan, copied for each test."""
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


def test_repo_map(baseline_run):
    m = baseline_run.read("02-repo-map.json")
    assert {"id": "greeting_test", "files": ["src/greeting_test.cpp"]} in m["test_targets"]
    assert {"source": "src/greeting.cpp", "tests": ["greeting_test"], "from": "naming"} in m["test_map"]
    assert any(s["signature"] == "std::string greeting(std::string_view name)" for s in m["symbols"])


def test_baseline(baseline_run):
    b = baseline_run.read("03-baseline.json")
    assert b["verdict"]["accepted"] and {t["id"] for t in b["tests"]} == {"greeting_test", "hello_runs"}


def test_whole_case_passes(tmp_path):
    result = replay_case(Run(tmp_path / "run"), CASE)
    assert result["passed"], result
    assert (result["red_commits"], result["green_commits"]) == (1, 1)


@pytest.mark.parametrize("patch, reason", [
    ("red-unplanned-symbol", "build failed (other)"),
    ("red-touches-source", "may only change test files"),
])
def test_red_rejects(run, patch, reason):
    replay.apply_edit(run, BAD / f"{patch}.patch")
    with pytest.raises(StepError, match=reason.replace("(", r"\(").replace(")", r"\)")):
        checks.check_red(run, "custom-salutation")
    assert not run.read("07-red/custom-salutation.json")["verdict"]["accepted"]


def test_hidden_syntax_error_goes_back_to_red(run):
    """GCC reports only the missing-symbol error, so red accepts this test; green must
    then send it back to the test writer rather than blame the implementer."""
    replay.apply_edit(run, BAD / "red-syntax.patch")
    checks.check_red(run, "custom-salutation")
    replay.apply_edit(run, GOOD / "green" / "custom-salutation.patch")
    with pytest.raises(StepError, match="back to the test writer"):
        checks.check_green(run, "custom-salutation")
    assert run.read("08-green/custom-salutation.json")["verdict"]["outcome"] == "back_to_red"


def test_red_rejects_no_change(run):
    with pytest.raises(StepError, match="nothing changed"):
        checks.check_red(run, "custom-salutation")


@pytest.mark.parametrize("patch, reason", [
    ("green-edits-test", "may not change tests"),
    ("green-breaks-default", "failing: greeting_test"),
])
def test_green_rejects(run, patch, reason):
    replay.apply_edit(run, GOOD / "red" / "custom-salutation.patch")
    checks.check_red(run, "custom-salutation")
    replay.apply_edit(run, BAD / f"{patch}.patch")
    with pytest.raises(StepError, match=reason):
        checks.check_green(run, "custom-salutation")


def test_guard_must_pass(run):
    """A guard test that fails today is a wrong guard, and is rejected."""
    replay.apply_edit(run, BAD / "red-syntax.patch")
    with pytest.raises(StepError, match="guard test must build and pass"):
        checks.check_red(run, "default-salutation")


def test_steps_are_repeatable(tmp_path, baseline_run):
    other = Run(tmp_path / "again")
    repo.intake(other, CASE)
    repo.repo_map(other)
    repo.baseline(other)
    for name in ("01-cr.json", "02-repo-map.json", "03-baseline.json"):
        assert other.read(name) == baseline_run.read(name), name

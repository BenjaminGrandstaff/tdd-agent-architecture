"""Tests the code check of test plans, with no model. Uses the level 1 and 2 cases."""
import copy
import json
import shutil
from pathlib import Path

import pytest

from pipeline import planner, repo, replay
from pipeline.core import Run, StepError

CASES = Path(__file__).resolve().parent.parent / "cases"


def prepared(tmp_path_factory, level):
    run = Run(tmp_path_factory.mktemp(level) / "run")
    repo.intake(run, CASES / level)
    repo.repo_map(run)
    replay.copy_step(run, CASES / level / "replay", "04-criteria.json", "criteria")
    return run


@pytest.fixture(scope="module")
def l1(tmp_path_factory):
    return prepared(tmp_path_factory, "level-1")


@pytest.fixture(scope="module")
def l2(tmp_path_factory):
    return prepared(tmp_path_factory, "level-2")


def plan(level):
    return json.loads((CASES / level / "replay" / "06-test-plan.json").read_text())


@pytest.mark.parametrize("level", ["level-1", "level-2"])
def test_hand_written_plans_pass(level, l1, l2):
    run = {"level-1": l1, "level-2": l2}[level]
    assert planner.check_plan(run, plan(level)) == []


def test_rejects_a_source_file(l1):
    p = plan("level-1")
    p["tests"][0]["file"] = "src/greeting.cpp"
    assert any("is not a test file" in x for x in planner.check_plan(l1, p))


def test_rejects_an_uncovered_criterion(l1):
    p = plan("level-1")
    p["tests"] = [t for t in p["tests"] if t["criterion"] != "AC3"]
    assert any("no test for criteria AC3" in x for x in planner.check_plan(l1, p))


def test_rejects_duplicate_ids(l1):
    p = plan("level-1")
    p["tests"].append(copy.deepcopy(p["tests"][0]))
    assert "test ids must be unique" in planner.check_plan(l1, p)


def test_rejects_a_new_test_file_named_after_nothing(l2):
    p = plan("level-2")
    p["tests"][0]["file"] = "tests/unit/test_listing.py"
    assert any("no source file matches" in x for x in planner.check_plan(l2, p))


def test_rejects_a_new_test_file_outside_the_test_folder(l2):
    p = plan("level-2")
    p["tests"][0]["file"] = "test_jenkins_job.py"
    assert any("new test files go in tests/unit/" in x for x in planner.check_plan(l2, p))


def test_rejects_a_signature_as_a_symbol(l1):
    p = plan("level-1")
    p["tests"][0]["symbols"] = ['greeting(std::string_view name, std::string_view salutation)']
    with pytest.raises(StepError, match="does not match test-plan"):
        planner.check_plan(l1, p)


def test_rejects_empty_inputs(l1):
    p = plan("level-1")
    p["tests"][0]["inputs"] = " "
    assert any("inputs are empty" in x for x in planner.check_plan(l1, p))


def test_packet_holds_no_hidden_tests(l2):
    text = planner.packet(l2)
    assert "an-even-longer-name-of-30-char" not in text and "test_hidden" not in text
    assert "jenkins-job" in text and "tests/unit/conftest.py" in text


def test_rejects_an_invented_function(l2):
    p = plan("level-2")
    p["tests"][0]["symbols"] = ["list_jobs"]
    assert any("list_jobs is neither in the code nor asked for" in x for x in planner.check_plan(l2, p))

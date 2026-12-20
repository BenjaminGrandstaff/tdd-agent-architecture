"""Step 8a, proof: every criterion asking for new behavior needs a test that fails without
the change. Uses the level 2 case (pytest, so outcomes are known per test function).
Needs podman and the tdd-python image."""
import json
import shutil
from pathlib import Path

import pytest

from pipeline import proof
from pipeline.__main__ import replay_case
from pipeline.core import Run, StepError

CASE = Path(__file__).resolve().parent.parent / "cases" / "level-2"
TESTS = "tests/unit/test_jenkins_job.py"


@pytest.fixture(scope="module")
def done(tmp_path_factory):
    run = Run(tmp_path_factory.mktemp("done") / "run")
    replay_case(run, CASE)
    return run


@pytest.fixture
def run(done, tmp_path):
    shutil.copytree(done.path, tmp_path / "run", symlinks=True)
    return Run(tmp_path / "run")


def test_finished_case_is_proven(done):
    result = done.read("09-proof.json")
    assert result["unproven"] == [] and set(result["proven"]) == {"AC1", "AC2", "AC3"}
    assert not done.file("11-stop.json").exists()


def add_test(run, criterion, name, body, outcome="already_passing"):
    """A new_behavior test added after the change, as the red step would commit it."""
    path = run.work / run.read("00-run.json")["subdir"] / TESTS
    path.write_text(path.read_text() + f"\n\ndef {name}():\n    {body}\n")
    run.git("commit", "-qam", f"test: {name}")
    plan = run.read("06-test-plan.json")
    plan["tests"] = [t for t in plan["tests"] if t["criterion"] != criterion] + [{
        "id": name.replace("_", "-"), "criterion": criterion, "file": TESTS, "name": name,
        "asserts": "a", "fails_today_because": "f", "expected_failure_kind": "assertion",
        "kind": "new_behavior", "symbols": [], "inputs": "i"}]
    run.write("06-test-plan.json", plan)
    log = run.read("09-attempts.json")
    log[name.replace("_", "-")] = {"outcome": outcome}
    run.write("09-attempts.json", log)


def test_test_that_passes_on_the_original_source_proves_nothing(run):
    add_test(run, "AC3", "test_vacuous", "assert True")
    assert list(proof.check(run)) == ["AC3"]
    assert run.read("09-proof.json")["on_original_source"]["test-vacuous"]["how"] == "by test name"
    assert run.git("status", "--short") == ""            # the undo was put back
    with pytest.raises(StepError, match="AC3") as e:
        proof.prove(run)
    assert e.value.code == 2


def test_already_passing_test_that_fails_on_the_original_source_proves(run):
    # As if AC2's test had passed when written: it still fails without the change
    plan = run.read("06-test-plan.json")
    for t in plan["tests"]:
        if t["id"] == "columns-line-up":
            t["name"] = "test_list_lines_up_columns"
    run.write("06-test-plan.json", plan)
    log = run.read("09-attempts.json")
    log["columns-line-up"]["outcome"] = "already_passing"
    run.write("09-attempts.json", log)
    assert proof.check(run) == {}
    original = run.read("09-proof.json")["on_original_source"]["columns-line-up"]
    assert original == {"outcome": "failed", "how": "by test name"}

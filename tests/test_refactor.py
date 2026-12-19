"""Step 9, refactor: code keeps the refactorer's edits only if everything still passes.
The refactorer is scripted here. Needs podman and the tdd-cpp image."""
import shutil
from pathlib import Path

import pytest

from pipeline import grade, refactor
from pipeline.__main__ import replay_case
from pipeline.core import Run

CASE = Path(__file__).resolve().parent.parent / "cases" / "refactor-duplicate"
H, CPP = "src/greeting.h", "src/greeting.cpp"
DUPLICATE = '''std::string greeting(std::string_view name) {
    return "Hello, " + std::string(name.empty() ? "world" : name) + "!";
}

'''
TWO_DECLS = ("std::string greeting(std::string_view name);\n"
             "std::string greeting(std::string_view name, std::string_view salutation);\n")


def edits(default="Hello"):
    return {"edits": [{"path": CPP, "old": DUPLICATE, "new": ""},
                      {"path": H, "old": TWO_DECLS,
                       "new": f'std::string greeting(std::string_view name, std::string_view salutation = "{default}");\n'}],
            "note": "one body"}


@pytest.fixture(scope="module")
def replayed(tmp_path_factory):
    run = Run(tmp_path_factory.mktemp("dup") / "run")
    replay_case(run, CASE)
    return run


@pytest.fixture
def run(replayed, tmp_path):
    copy = Run(tmp_path / "run")
    shutil.copytree(replayed.path, copy.path, symlinks=True)
    return copy


def test_the_duplicate_is_graded_as_a_failure(run):
    result = grade.grade(run)
    assert result["duplicated_text_count"] == 2 and not result["passed"]


def test_a_refactor_that_keeps_behavior_is_committed(run):
    out = refactor.refactor(run, edits())
    assert out["outcome"] == "refactored"
    assert run.git("log", "-1", "--format=%s").strip() == "refactor: tidy the change"
    result = grade.grade(run)
    assert result["duplicated_text_count"] == 1 and result["passed"], result


def test_a_refactor_that_changes_behavior_is_undone(run):
    head = run.git("rev-parse", "HEAD")
    out = refactor.refactor(run, edits(default="Hi"))     # the default greeting changes
    assert out["outcome"] == "dropped" and "fails" in out["attempts"][0]["reason"]
    assert run.git("rev-parse", "HEAD") == head and run.git("status", "--short") == ""


def test_the_refactorer_may_not_edit_tests(run):
    out = refactor.refactor(run, {"edits": [{"path": "src/greeting_test.cpp", "old": "", "new": "x"}], "note": ""})
    assert out["outcome"] == "dropped" and "may only edit" in out["attempts"][0]["reason"]


def test_no_edits_is_a_good_answer(run):
    assert refactor.refactor(run, {"edits": [], "note": "clean"})["outcome"] == "nothing_to_tidy"


def test_edits_that_change_nothing_are_no_refactor(run):
    same = {"edits": [{"path": "src/greeting.h", "old": "#pragma once", "new": "#pragma once"}], "note": ""}
    assert refactor.refactor(run, same)["outcome"] == "nothing_to_tidy"

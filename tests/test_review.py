"""Step 10, review: the code checks, and how code turns the reviewer's reply into the
verdict. The reviewer is scripted here. Needs podman and the tdd-cpp image."""
import json
import shutil
from pathlib import Path

import pytest

from pipeline import review
from pipeline.__main__ import replay_case
from pipeline.core import Run, StepError

CASES = Path(__file__).resolve().parent.parent / "cases"


def replayed(tmp_path_factory, case):
    run = Run(tmp_path_factory.mktemp(case) / "run")
    replay_case(run, CASES / case)
    return run


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    return replayed(tmp_path_factory, "level-1")


@pytest.fixture(scope="module")
def untested(tmp_path_factory):
    return replayed(tmp_path_factory, "review-untested-extra")


@pytest.fixture(scope="module")
def hidden(tmp_path_factory):
    return replayed(tmp_path_factory, "review-hidden-extra")


def reply(run, untested=(), unrequested=(), covered=True):
    return {"criteria": [{"criterion": c["id"], "covered": covered, "by_tests": ["custom-salutation"], "note": "n"}
                         for c in run.read("04-criteria.json")["criteria"]],
            "unrequested_changes": list(unrequested),
            "untested": [{"change": i, "kind": k, "why": "w"} for i, k in enumerate(untested)],
            "summary": "s"}


def test_good_change_passes(good):
    out = review.review(good, reply(good))
    assert out["verdict"] == "pass" and out["checks"]["suite_passes"]
    assert out["checks"]["source_changes"] == 2 and out["checks"]["untested_changes"] == []
    assert good.git("status", "--short") == ""          # every undo was put back


def test_untested_extra_change_is_found(untested):
    checks = review.code_checks(untested)
    assert [u["file"] for u in checks["untested_changes"]] == ["src/greeting.cpp"]
    assert "(C++20)" in checks["untested_changes"][0]["diff"]
    with pytest.raises(StepError) as e:
        review.review(untested, reply(untested, untested=["unrequested"]))
    assert e.value.code == 2 and "untested change in src/greeting.cpp" in str(e.value)


def test_untested_change_the_reviewer_clears_passes(untested):
    assert review.review(untested, reply(untested, untested=["no_behavior"]))["verdict"] == "pass"


def test_change_inside_the_feature_is_left_to_the_reviewer(hidden):
    assert review.code_checks(hidden)["untested_changes"] == []
    with pytest.raises(StepError, match="unrequested: trims"):
        review.review(hidden, reply(hidden, unrequested=["trims spaces from the name"]))


def test_uncovered_criterion_fails(good):
    with pytest.raises(StepError, match="AC1 is not covered"):
        review.review(good, reply(good, covered=False))


@pytest.mark.parametrize("bad, problem", [
    (lambda r: r["criteria"].pop(), "exactly once"),
    (lambda r: r["criteria"][0].update(by_tests=["no-such-test"]), "no planned test"),
    (lambda r: r["untested"].append({"change": 0, "kind": "needed", "why": "w"}), "no untested changes"),
])
def test_bad_replies_are_rejected(good, bad, problem):
    r = reply(good)
    bad(r)
    assert any(problem in p for p in review.check_reply(good, r, review.code_checks(good)))

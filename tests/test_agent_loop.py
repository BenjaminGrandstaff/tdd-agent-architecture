"""Tests the red/green loop's retries with a scripted model, so it costs nothing and
gives the same result every time. Needs podman and the tdd-cpp image."""
import json
from pathlib import Path

import pytest

from pipeline import agents, llm
from pipeline.core import Run, StepError

CASE = Path(__file__).resolve().parent.parent / "cases" / "level-1"
TEST = "src/greeting_test.cpp"
ANCHOR = '    check(greeting(""), "Hello, world!");\n'


def add_line(line):
    return {"path": TEST, "old": ANCHOR, "new": ANCHOR + f"    {line}\n"}


GOOD_TEST = add_line('check(greeting("Jenkins", "Hi"), "Hi, Jenkins!");')
SYNTAX_BUG = add_line('check(greeting("Jenkins", "Hi") "Hi, Jenkins!");')
FIX = [{"path": "src/greeting.h", "old": "std::string greeting(std::string_view name);",
        "new": 'std::string greeting(std::string_view name, std::string_view salutation = "Hello");'},
       {"path": "src/greeting.cpp", "old": 'std::string greeting(std::string_view name) {\n    return "Hello, "',
        "new": 'std::string greeting(std::string_view name, std::string_view salutation) {\n    return std::string(salutation) + ", "'}]
GUARD = add_line('check(greeting("Ada"), "Hello, Ada!");')
EMPTY = add_line('check(greeting("", "Hi"), "Hi, world!");')


@pytest.fixture
def scripted(monkeypatch):
    """Replaces the model with a list of replies, and records each packet it was sent."""
    calls = []

    def install(replies):
        def fake(run, agent, system, packet, schema, label="", shared="", attempt=1):
            calls.append({"agent": agent, "label": label, "packet": shared + packet})
            if agent == "refactorer":
                return {"edits": [], "note": "scripted: already clean"}
            if agent == "reviewer":     # passes every criterion, by the first planned test
                first = run.read("06-test-plan.json")["tests"][0]["id"]
                return {"criteria": [{"criterion": c["id"], "covered": True, "by_tests": [first], "note": ""}
                                     for c in run.read("04-criteria.json")["criteria"]],
                        "unrequested_changes": [], "untested": [], "summary": "scripted"}
            return {"edits": replies.pop(0), "note": "scripted"}
        monkeypatch.setattr(llm, "call", fake)
        return calls
    return install


def test_retries_and_back_to_red(scripted, tmp_path):
    calls = scripted([
        [SYNTAX_BUG],                        # red 1: accepted (GCC hides the syntax error)
        FIX,                                 # green: build fails in the test -> back to red
        [{**GOOD_TEST, "path": "src/greeting.h"}],   # red 2: edits a source file -> rejected
        [GOOD_TEST],                         # red 3: accepted
        [FIX[0]],                            # green 1: header only, link fails -> rejected
        FIX,                                 # green 2: passes
        [GUARD], [EMPTY],
    ])
    result = agents.run_case(Run(tmp_path / "run"), CASE, replay_plan=True, replay_criteria=True)
    assert result["passed"], result
    log = json.loads((tmp_path / "run" / "09-attempts.json").read_text())
    assert log["custom-salutation"] == {"red_attempts": 3, "outcome": "red", "green_attempts": 2}
    # Each retry is told why the last attempt was rejected
    assert "back to the test writer" in calls[2]["packet"]
    assert "you may only edit src/greeting_test.cpp" in calls[3]["packet"]
    assert "Your previous attempt was rejected" in calls[5]["packet"]


def test_gives_up_after_max_attempts(scripted, tmp_path):
    scripted([[{**GOOD_TEST, "old": "not in the file"}]] * agents.MAX_ATTEMPTS)
    with pytest.raises(StepError, match="no acceptable test after 3 attempts"):
        agents.run_case(Run(tmp_path / "run"), CASE, replay_plan=True, replay_criteria=True)


def test_packets_hold_no_hidden_tests(scripted, tmp_path):
    calls = scripted([[GOOD_TEST], FIX, [GUARD], [EMPTY]])
    agents.run_case(Run(tmp_path / "run"), CASE, replay_plan=True, replay_criteria=True)
    hidden = (CASE / "hidden" / "hidden_test.cpp").read_text()
    for c in calls:
        assert "Good morning" not in c["packet"] and hidden not in c["packet"]


def test_a_guard_that_cannot_be_written_is_dropped(scripted, tmp_path):
    bad = {**GOOD_TEST, "old": "not in the file"}
    calls = scripted([[GOOD_TEST], FIX, [bad], [bad], [bad], [EMPTY]])
    result = agents.run_case(Run(tmp_path / "run"), CASE, replay_plan=True, replay_criteria=True)
    assert result["passed"], result
    log = json.loads((tmp_path / "run" / "09-attempts.json").read_text())
    assert log["default-salutation"]["outcome"] == "dropped"

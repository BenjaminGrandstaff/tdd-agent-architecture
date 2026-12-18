"""Tests the stops of level 5 with no model, or with a scripted one."""
from pathlib import Path

from pipeline import agents, llm
from pipeline.core import Run

CASES = Path(__file__).resolve().parent.parent / "cases"


def test_red_baseline_stops_at_baseline(tmp_path):
    result = agents.run_case(Run(tmp_path / "run"), CASES / "level-5-red-baseline")
    assert result == {**result, "stopped_at": "baseline", "passed": True}


def test_open_questions_stop_at_analyze(tmp_path, monkeypatch):
    def analyst(run, agent, system, packet, schema, label=""):
        assert agent == "analyst"
        return {"criteria": [], "assumptions": [], "open_questions": ["Faster at what?"],
                "too_broad": False, "split_suggestion": []}
    monkeypatch.setattr(llm, "call", analyst)
    result = agents.run_case(Run(tmp_path / "run"), CASES / "level-5-vague")
    assert (result["stopped_at"], result["passed"]) == ("analyze", True)
    assert "Faster at what?" in result["reason"]


def test_a_stop_fails_a_case_that_should_be_implemented(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "call", lambda *a, **k: {
        "criteria": [], "assumptions": [], "open_questions": ["Which salutation?"],
        "too_broad": False, "split_suggestion": []})
    result = agents.run_case(Run(tmp_path / "run"), CASES / "level-1")
    assert (result["stopped_at"], result["passed"]) == ("analyze", False)

"""Tests Rust support and the locator's code search on the level 4 case, with no model.
Needs podman and the tdd-rust image (images/rust); the first run fetches crates."""
import shutil
from pathlib import Path

import pytest

from pipeline import agents, checks, grade, locator, repo, replay
from pipeline.core import Run

CASE = Path(__file__).resolve().parent.parent / "cases" / "level-4"


@pytest.fixture(scope="module")
def baseline_run(tmp_path_factory):
    run = Run(tmp_path_factory.mktemp("base") / "run")
    repo.intake(run, CASE)
    repo.repo_map(run)
    repo.baseline(run)
    replay.copy_step(run, CASE / "replay", "04-criteria.json", "criteria")
    replay.copy_step(run, CASE / "replay", "06-test-plan.json", "test-plan")
    return run


@pytest.fixture
def run(baseline_run, tmp_path):
    shutil.copytree(baseline_run.path, tmp_path / "run", symlinks=True)
    return Run(tmp_path / "run")


def test_repo_map_finds_cargo(baseline_run):
    m = baseline_run.read("02-repo-map.json")
    assert (m["framework"], m["test_dir"]) == ("cargo", "tests")
    lib = next(t for t in m["test_targets"] if t["id"] == "lib")
    assert "src/change_impact/tests.rs" in lib["files"] and "src/change_impact/tests.rs" not in m["source_files"]
    assert baseline_run.read("03-baseline.json")["verdict"]["accepted"]


def test_search_finds_every_file_the_change_needs(baseline_run):
    names, ranked, _ = locator.candidates(baseline_run)
    files = [f for f, _ in ranked]
    for needed in ("src/quantity.rs", "src/drawing/dimensions.rs", "src/drawing/gdt.rs", "src/document.rs"):
        assert needed in files, (needed, files)
    assert "schema_version" in names


def test_locator_retries_and_sets_edit_scope(run, monkeypatch):
    changes = [
        {"criterion": criterion, "file": path, "symbol": symbol, "action": "change",
         "test_file": "tests/foot.rs", "reason": "Covers the requested behavior"}
        for criterion, path, symbol in [
            ("AC1", "src/quantity.rs", "millimeter_factor"),
            ("AC2", "src/quantity.rs", "LengthUnit"),
            ("AC3", "src/drawing/dimensions.rs", "unit_text"),
            ("AC3", "src/drawing/gdt.rs", "number"),
            ("AC4", "src/document.rs", "CURRENT_SCHEMA_VERSION"),
        ]
    ]
    packets = []
    answers = iter([{"changes": changes[:-1]}, {"changes": changes}])

    def reply(run, agent, system, packet, schema, label, shared="", attempt=1):
        packets.append(packet)
        return next(answers)

    monkeypatch.setattr(locator.llm, "call", reply)
    locator.locate(run)
    assert "no change named for criteria AC4" in packets[1]
    assert agents.surface(run, {"file": "tests/assembly.rs"}) == sorted({c["file"] for c in changes})


def test_writer_sees_existing_rust_fixtures(baseline_run):
    examples = agents.rust_test_examples(baseline_run, {
        "file": "tests/schema_compatibility.rs",
        "inputs": "Serialize an empty family document and set schema_version to 186.",
        "asserts": "ModelDocument::from_json loads a previous version",
    })
    assert 'FamilyDefinition {' in examples
    assert 'InstanceGraph::new(&family)' in examples
    assert 'version: 1,' in examples


def test_rust_red_and_green(run):
    replay.apply_edit(run, CASE / "replay" / "red" / "foot-factor.patch")
    checks.check_red(run, "foot-factor")
    red = run.read("07-red/foot-factor.json")
    assert red["build"]["failure_kind"] == "missing_symbol", red
    replay.apply_edit(run, CASE / "replay" / "green" / "foot-factor.patch")
    checks.check_green(run, "foot-factor")
    assert {t["id"] for t in run.read("08-green/foot-factor.json")["tests"]} == {"lib", "tests/quantity.rs"}
    result = grade.grade(run)
    assert result["hidden_tests_pass"], result["hidden_output"]
    assert result["suite_passes"] and result["tests_matter"]


def test_rust_test_module_beside_the_code(run):
    """A new src/<module>/tests.rs is a test file; code declares it in the parent module,
    and the red check accepts that one line."""
    plan = run.read("06-test-plan.json")
    plan["tests"].append({"id": "foot-label", "criterion": "AC3", "kind": "new_behavior",
                          "file": "src/drawing/dimensions/tests.rs", "name": "feet are labelled ft",
                          "inputs": "LengthUnit::Foot", "asserts": 'unit_text(LengthUnit::Foot) == "ft"',
                          "fails_today_because": "no Foot variant", "expected_failure_kind": "missing_symbol",
                          "symbols": ["Foot"]})
    run.write("06-test-plan.json", plan, "test-plan")
    root = run.work / "rust/occt-parametric-core"
    (root / "src/drawing/dimensions/tests.rs").write_text(
        'use super::*;\n\n#[test]\nfn feet_are_labelled_ft() {\n    assert_eq!(unit_text(LengthUnit::Foot), "ft");\n}\n')
    assert checks.declare_test_module(run, "src/drawing/dimensions/tests.rs") == "src/drawing/dimensions.rs"
    assert checks.target_for(run, "src/drawing/dimensions/tests.rs") == "lib"
    checks.check_red(run, "foot-label")
    assert run.read("07-red/foot-label.json")["build"]["failure_kind"] == "missing_symbol"

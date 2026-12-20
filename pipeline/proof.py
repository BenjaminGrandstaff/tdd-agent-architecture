"""Step 8a: proof. Every criterion that asks for new behavior needs a test that fails
without the change; otherwise its tests prove nothing. Code decides this by running the
final tests against the original source. No model involved, except the planner when a
criterion has no such test.

A test that went red at its own red step proves its criterion. One that was "already
passing" there may only have been met by an earlier step's change, so it is run again
with the whole source diff undone."""
import subprocess
import tempfile
from pathlib import Path

from . import checks
from .core import StepError
from .repo import build, run_tests


def new_behavior_by_criterion(run):
    by = {}
    for t in run.read("06-test-plan.json")["tests"]:
        if t["kind"] == "new_behavior":
            by.setdefault(t["criterion"], []).append(t)
    return by


def undo_source(run):
    """Undoes the source diff in the working copy, keeping the tests (and the test module
    declarations, which are pipeline glue). Returns False if it does not apply."""
    from .review import hunks, source_files
    parts = hunks(run, source_files(run))
    if not parts:
        return True
    by_file = {}
    for p in parts:
        by_file.setdefault(p["file"], [p["header"]]).append(p["hunk"])
    with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False) as f:
        f.write("".join("".join(v) for v in by_file.values()))
    undo = subprocess.run(["git", "-C", str(run.work), "apply", "-R", "--unidiff-zero", f.name],
                          capture_output=True, text=True)
    Path(f.name).unlink()
    return undo.returncode == 0


def on_original(run, tests):
    """Outcome of each test (by id) with the source diff undone: passed, failed, or
    failed because the tests do not build against the original source."""
    head = run.git("rev-parse", "HEAD").strip()
    try:
        if not undo_source(run):
            raise RuntimeError("the source diff does not undo cleanly")
        ok, _ = build(run)
        suite = run_tests(run) if ok else {"tests": []}
        by_target = {e["id"]: e for e in suite["tests"]}
        out = {}
        for t in tests:
            entry = by_target.get(checks.target_for(run, t["file"]))
            if not ok or entry is None:
                out[t["id"]] = {"outcome": "failed", "how": "does not build or run"}
            elif t.get("name") in entry.get("cases", {}):
                out[t["id"]] = {"outcome": entry["cases"][t["name"]], "how": "by test name"}
            else:                       # CTest, or a test named differently: the whole target
                out[t["id"]] = {"outcome": entry["outcome"], "how": "by target"}
        return out
    finally:
        run.git("reset", "-q", "--hard", head)
        run.git("clean", "-qfd")


def check(run):
    """Writes 09-proof.json. Returns the unproven criteria: {criterion: [tests]}."""
    log = run.read("09-attempts.json")
    by = new_behavior_by_criterion(run)
    red = {c for c, ts in by.items() if any(log.get(t["id"], {}).get("outcome") == "red" for t in ts)}
    rest = [t for c, ts in by.items() if c not in red for t in ts
            if log.get(t["id"], {}).get("outcome") == "already_passing"]
    original = on_original(run, rest) if rest else {}
    proven = {c: "went red" for c in red}
    unproven = {}
    for c, ts in by.items():
        if c in red:
            continue
        failing = [t["id"] for t in ts if original.get(t["id"], {}).get("outcome") == "failed"]
        if failing:
            proven[c] = f"fails without the change: {', '.join(failing)}"
        else:
            unproven[c] = ts
    run.write("09-proof.json", {"proven": proven, "unproven": sorted(unproven),
                                "on_original_source": original})
    return unproven


def prove(run):
    """Step 8a: stops the run (exit 2) if a criterion has no test that fails without the change."""
    unproven = check(run)
    if unproven:
        raise StepError("no test shows the change for " + "; ".join(
            f"{c} (its tests {', '.join(t['id'] for t in ts)} pass on the original source too)"
            for c, ts in sorted(unproven.items())) + ": the criterion may already be met, "
            "or its tests need inputs the original code gets wrong", code=2)
    print("  proof  every criterion has a test that fails without the change")

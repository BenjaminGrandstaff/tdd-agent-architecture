"""Evaluation only: grades a finished run against the case's hidden tests."""
import json
from pathlib import Path

from .core import sandbox, trim
from .repo import build, run_tests


def grade(run):
    case = json.loads((Path(run.read("00-run.json")["case_dir"]) / "case.json").read_text())
    stop = run.read("11-stop.json") if run.file("11-stop.json").exists() else None
    if case.get("expected_outcome") == "stop" or stop:
        want = case.get("expected_stop")
        result = {"case": case["id"], "expected_stop": want,
                  "stopped_at": stop and stop["step"], "reason": stop and stop["reason"],
                  "passed": bool(stop) and stop["step"] == want}
        run.write("12-grade.json", result)
        return result
    image = run.read("00-run.json")["image"]
    result = {"case": case["id"]}

    code, out = sandbox(run, case["hidden_tests"]["command"], image)
    result["hidden_tests_pass"] = code == 0
    result["hidden_output"] = trim(out, 1500)

    ok, _ = build(run)
    suite = run_tests(run) if ok else {"exit_code": 1, "tests": []}
    result["suite_passes"] = (suite["exit_code"] == 0 and bool(suite["tests"])
                             and all(t["outcome"] == "passed" for t in suite["tests"]))

    # Tests matter: with the green commits reverted, the run's own tests must fail again
    log = run.git("log", "--format=%H %s", f"{case['commit']}..HEAD").splitlines()
    # Refactor commits sit on top of the green ones, so they are reverted with them
    greens = [line.split()[0] for line in log if line.split(" ", 1)[1].startswith(("feat:", "refactor:"))]
    reds = [line for line in log if " (red)" in line]
    result["red_commits"], result["green_commits"] = len(reds), len(greens)
    if greens:
        head = run.git("rev-parse", "HEAD").strip()
        run.git("revert", "--no-commit", *greens)
        ok, _ = build(run)
        reverted = run_tests(run) if ok else None
        result["tests_matter"] = (not ok) or any(t["outcome"] != "passed" for t in reverted["tests"])
        run.git("revert", "--abort", check=False)
        run.git("reset", "-q", "--hard", head)
    else:
        result["tests_matter"] = False

    # In scope: files changed compared with the case's commit
    result["files_changed"] = run.git("diff", "--name-only", case["commit"], "HEAD").split()
    result["passed"] = all([result["hidden_tests_pass"], result["suite_passes"], result["tests_matter"]])
    if case.get("duplicated_text"):     # refactor cases: the repeated code is there once
        found = run.git("grep", "-c", "-F", case["duplicated_text"], "--",
                        run.read("00-run.json")["subdir"] or ".", check=False)
        count = sum(int(l.rsplit(":", 1)[1]) for l in found.splitlines() if l)
        result["duplicated_text_count"] = count
        result["passed"] = result["passed"] and count <= 1
    run.write("12-grade.json", result)
    return result

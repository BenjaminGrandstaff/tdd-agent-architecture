"""Runs one step, or a whole case with replayed agents.

    python -m pipeline intake   --run RUN --case CASE
    python -m pipeline repo-map --run RUN
    python -m pipeline baseline --run RUN
    python -m pipeline red      --run RUN --test ID     (check the test the agent wrote)
    python -m pipeline green    --run RUN --test ID     (check the agent's fix)
    python -m pipeline grade    --run RUN               (evaluation: hidden tests)
    python -m pipeline replay   --run RUN --case CASE   (every step, agents replayed)
    python -m pipeline run      --run RUN --case CASE   (every step; the test planner, test writer
                                                         and implementer are real agents via claude -p;
                                                         --replay-plan and --replay-criteria use the
                                                         case's hand-written plan or criteria)

Exit codes: 0 done, 1 failed, 2 stopped for a person.
"""
import argparse
import json
import sys
from pathlib import Path

from . import agents, checks, grade, proof, repo, replay, review
from . import refactor as refactorer
from .core import Run, StepError


def replay_case(run, case_dir, replay_name="replay", real_review=False, real_refactor=False):
    """Every step for a case, with agent steps replayed from hand-written files; with
    real_refactor or real_review, that agent is the real one."""
    replay_dir = Path(case_dir) / replay_name
    repo.intake(run, case_dir)
    repo.repo_map(run)
    repo.baseline(run)
    replay.copy_step(run, replay_dir, "04-criteria.json", "criteria")
    replay.copy_step(run, replay_dir, "06-test-plan.json", "test-plan")
    for test in run.read("06-test-plan.json")["tests"]:
        replay.apply_edit(run, replay_dir / "red" / f"{test['id']}.patch")
        checks.check_red(run, test["id"])
        outcome = run.read(f"07-red/{test['id']}.json")["verdict"]["outcome"]
        print(f"  red    {test['id']}: {outcome}")
        if outcome == "red":
            replay.apply_edit(run, replay_dir / "green" / f"{test['id']}.patch")
            checks.check_green(run, test["id"])
            print(f"  green  {test['id']}: passes")
    log = {t["id"]: {"outcome": run.read(f"07-red/{t['id']}.json")["verdict"]["outcome"]}
           for t in run.read("06-test-plan.json")["tests"]}
    run.write("09-attempts.json", log)
    try:
        proof.prove(run)
    except StepError as e:
        if e.code != 2:
            raise
        run.write("11-stop.json", {"step": "proof", "reason": str(e)})
        return grade.grade(run)
    edits = replay_dir / "09-refactor.json"
    if real_refactor or edits.exists():   # without either, no refactor step
        refactorer.refactor(run, None if real_refactor else json.loads(edits.read_text()))
    reply = replay_dir / "10-review.json"
    if real_review or reply.exists():   # without either, no review step
        try:
            review.review(run, None if real_review else json.loads(reply.read_text()))
        except StepError as e:
            if e.code != 2:
                raise
            run.write("11-stop.json", {"step": "review", "reason": str(e)})
    return grade.grade(run)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=["intake", "repo-map", "baseline", "red", "green", "proof", "refactor", "review", "grade", "replay", "run"])
    p.add_argument("--run", required=True)
    p.add_argument("--case")
    p.add_argument("--test")
    p.add_argument("--replay-plan", action="store_true")
    p.add_argument("--replay-criteria", action="store_true")
    p.add_argument("--real-review", action="store_true", help="replay: the reviewer is the real agent")
    p.add_argument("--real-refactor", action="store_true", help="replay: the refactorer is the real agent")
    p.add_argument("--no-refactor", action="store_true", help="run: skip the refactor step")
    a = p.parse_args()
    run = Run(a.run)
    try:
        result = {"intake": lambda: repo.intake(run, a.case),
                  "repo-map": lambda: repo.repo_map(run),
                  "baseline": lambda: repo.baseline(run),
                  "red": lambda: checks.check_red(run, a.test),
                  "green": lambda: checks.check_green(run, a.test),
                  "proof": lambda: proof.prove(run),
                  "refactor": lambda: refactorer.refactor(run),
                  "review": lambda: review.review(run),
                  "grade": lambda: grade.grade(run),
                  "replay": lambda: replay_case(run, a.case, real_review=a.real_review, real_refactor=a.real_refactor),
                  "run": lambda: agents.run_case(run, a.case, a.replay_plan, a.replay_criteria,
                                                 refactor=not a.no_refactor)}[a.step]()
    except StepError as e:
        print(f"{a.step}: {'stopped' if e.code == 2 else 'failed'}: {e}", file=sys.stderr)
        sys.exit(e.code)
    if isinstance(result, dict) and a.step in ("grade", "replay", "run"):
        print(json.dumps({k: v for k, v in result.items() if k != "hidden_output"}, indent=2))
        if not result["passed"]:
            sys.exit(2 if result.get("stopped_at") else 1)


if __name__ == "__main__":
    main()

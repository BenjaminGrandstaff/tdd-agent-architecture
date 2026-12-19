#!/usr/bin/env python3
"""Applies the model-selection rule in docs/model-selection.md to two sweeps, and prints
ACCEPT, REJECT or INSUFFICIENT with the numbers behind it. The rule is fixed here, before
the data: change it only in a separate commit, never after seeing a result.

    python tools/decide.py evals/baseline evals/exp1-cheap-builders
    python tools/decide.py --quality-only evals/baseline evals/baseline-2   # a pipeline change

--quality-only applies rule 1 alone: for a change to the pipeline itself (a prompt, a
check), which may cost more but must not fail any case more often."""
import collections
import json
import sys
from pathlib import Path

MIN_RUNS = 3            # per case, in each sweep
MAX_COST_RATIO = 0.90   # candidate cost must be at most 90% of baseline's


def load(folder):
    rows = json.loads((Path(folder) / "results.json").read_text())
    by_case = collections.defaultdict(list)
    for r in rows:
        by_case[r["case"]].append(r)
    return by_case


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def agent_table(by_case):
    """Per agent, over every run: calls, first-try rate, retries and cost."""
    t = collections.defaultdict(lambda: collections.Counter())
    runs = sum(len(v) for v in by_case.values())
    for rows in by_case.values():
        for r in rows:
            for name, a in r["agents"].items():
                t[name].update({"tasks": a["tasks"], "first_try": a["first_try"],
                                "retries": a["retries"], "calls": a["calls"]})
                t[name]["cost"] += a["cost"]
    return {n: {"first_try": f"{c['first_try']}/{c['tasks']}", "retries": c["retries"],
                "cost_per_run": round(c["cost"] / runs, 3)} for n, c in sorted(t.items())}


def decide(baseline, candidate, quality_only=False):
    reasons, notes = [], []
    cases = sorted(set(baseline) | set(candidate))
    for case in cases:
        b, c = baseline.get(case, []), candidate.get(case, [])
        if len(b) < MIN_RUNS or len(c) < MIN_RUNS:
            return "INSUFFICIENT", [f"{case}: {len(b)} baseline and {len(c)} candidate runs; need {MIN_RUNS} each"], []
        # Rule 1, quality: no more failures than the baseline, case by case
        bf, cf = sum(not r["passed"] for r in b), sum(not r["passed"] for r in c)
        notes.append(f"{case}: passed {len(b) - bf}/{len(b)} baseline, {len(c) - cf}/{len(c)} candidate; "
                     f"cost ${mean([r['cost'] for r in b]):.2f} -> ${mean([r['cost'] for r in c]):.2f}")
        if cf / len(c) > bf / len(b):
            reasons.append(f"rule 1: {case} fails more often ({cf}/{len(c)} against {bf}/{len(b)})")
    # Rule 2, cost: each case counts once, whatever its number of runs
    b_cost = sum(mean([r["cost"] for r in baseline[c]]) for c in cases)
    c_cost = sum(mean([r["cost"] for r in candidate[c]]) for c in cases)
    notes.append(f"cost over the matrix (mean per case, summed): ${b_cost:.2f} -> ${c_cost:.2f} "
                 f"({c_cost / b_cost:.0%}; must be at most {MAX_COST_RATIO:.0%})")
    if c_cost > MAX_COST_RATIO * b_cost and not quality_only:
        reasons.append(f"rule 2: cost is {c_cost / b_cost:.0%} of baseline, above {MAX_COST_RATIO:.0%}")
    return ("REJECT" if reasons else "ACCEPT"), reasons, notes


def main():
    args = [a for a in sys.argv[1:] if a != "--quality-only"]
    baseline, candidate = load(args[0]), load(args[1])
    verdict, reasons, notes = decide(baseline, candidate, "--quality-only" in sys.argv)
    print("\n".join(notes))
    print("\nper agent, baseline:", json.dumps(agent_table(baseline), indent=1))
    print("per agent, candidate:", json.dumps(agent_table(candidate), indent=1))
    print(f"\n{verdict}" + "".join(f"\n- {r}" for r in reasons))
    sys.exit(0 if verdict == "ACCEPT" else 1)


if __name__ == "__main__":
    main()

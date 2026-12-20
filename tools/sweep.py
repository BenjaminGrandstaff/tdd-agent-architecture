#!/usr/bin/env python3
"""Runs a fixed matrix of cases under one model config and records the same metrics for
every run, for tools/decide.py. See docs/model-selection.md.

    python tools/sweep.py --config cheap-builders --cases level-1 level-2 --repeats 3 --out evals/exp1-cheap-builders
    python tools/sweep.py --collect runs/cost-level-1-1 runs/cost-level-1-2 --out evals/baseline

Runs go in runs/evals/<out name>/<case>-<n>; results.json goes in --out, and is appended
to, so a sweep can be resumed or topped up. A review-* case is a bad change replayed from
its files, checked by the real reviewer (pipeline replay --real-review)."""
import argparse
import collections
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def metrics(run_dir):
    """What decide.py needs from one finished run, read from its files."""
    run_dir = Path(run_dir)
    read = lambda name: json.loads((run_dir / name).read_text()) if (run_dir / name).exists() else None
    settings, grade, review = read("00-run.json"), read("12-grade.json") or {}, read("10-review.json")
    usage = [json.loads(l) for l in (run_dir / "usage.jsonl").read_text().splitlines()] \
        if (run_dir / "usage.jsonl").exists() else []
    agents = collections.defaultdict(lambda: {"calls": 0, "cost": 0.0, "tasks": {}, "models": set()})
    for u in usage:
        a = agents[u["agent"]]
        a["calls"] += 1
        a["cost"] += u.get("cost_usd") or 0
        a["models"].add(u.get("model", ""))
        # A task is one job for an agent: a planned test for the test writer and
        # implementer, the step for the others. Its attempts are its calls.
        task = u["label"] if u["agent"] in ("test-writer", "implementer") else "step"
        # Older logs have no attempt number: then each call to the same task is the next attempt
        a["tasks"][task] = max(a["tasks"].get(task, 0), u.get("attempt") or a["tasks"].get(task, 0) + 1)
    per_agent = {name: {"calls": a["calls"], "cost": round(a["cost"], 4),
                        "tasks": len(a["tasks"]),
                        "first_try": sum(1 for n in a["tasks"].values() if n == 1),
                        "retries": sum(n - 1 for n in a["tasks"].values()),
                        "models": sorted(m for m in a["models"] if m)}
                 for name, a in agents.items()}
    try:
        shown = str(run_dir.resolve().relative_to(ROOT))
    except ValueError:
        shown = run_dir.name
    return {"run": shown, "case": grade.get("case") or Path(settings["case_dir"]).name,
            "config": next((u.get("config") for u in usage if u.get("config")), "default"),
            "passed": bool(grade.get("passed")), "stopped_at": grade.get("stopped_at"),
            "hidden_tests_pass": grade.get("hidden_tests_pass"),
            "review": review and review["verdict"],
            "cost": round(sum(a["cost"] for a in per_agent.values()), 4),
            "agents": per_agent}


def save(out, rows):
    path = Path(out) / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    old = json.loads(path.read_text()) if path.exists() else []
    path.write_text(json.dumps(old + rows, indent=2) + "\n")
    return path


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", required=True)
    p.add_argument("--config")
    p.add_argument("--cases", nargs="*", default=[])
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--collect", nargs="*", default=[], help="record finished runs instead of running")
    a = p.parse_args()
    if a.collect:
        print(save(a.out, [metrics(r) for r in a.collect]))
        return
    env = {**os.environ, "TDD_MODELS": a.config or "default"}
    name = Path(a.out).name
    for case in a.cases:
        for n in range(1, a.repeats + 1):
            run = ROOT / "runs" / "evals" / name / f"{case}-{n}"
            if run.exists():                       # resumable: a finished run is not redone
                if (run / "12-grade.json").exists():
                    continue
                sys.exit(f"{run} exists but has no grade: remove it to rerun")
            log = run.with_suffix(".txt")
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "w") as f:
                how = ["replay", "--real-review"] if case.startswith("review-") else ["run"]
                subprocess.run([sys.executable, "-m", "pipeline", *how, "--run", str(run),
                                "--case", str(ROOT / "cases" / case)], cwd=ROOT, env=env,
                               stdout=f, stderr=subprocess.STDOUT)
            if not (run / "12-grade.json").exists():   # crashed: not data
                print(f"{case} {n}: no grade, see {log}", flush=True)
                continue
            stop = json.loads((run / "11-stop.json").read_text()) if (run / "11-stop.json").exists() else {}
            if "usage limit" in stop.get("reason", ""):
                # Cut off by the account's limit: not data. Moved aside, so the next sweep reruns it
                aside = ROOT / "runs" / "evals" / "_cut-off" / name / f"{case}-{n}"
                aside.parent.mkdir(parents=True, exist_ok=True)
                run.rename(aside.with_name(f"{aside.name}-{len(list(aside.parent.iterdir()))}"))
                sys.exit(f"{case} {n}: stopped by the usage limit; rerun the sweep when it resets")
            row = metrics(run)
            save(a.out, [row])
            print(f"{case} {n}: {'pass' if row['passed'] else 'FAIL'} ${row['cost']:.2f}", flush=True)


if __name__ == "__main__":
    main()

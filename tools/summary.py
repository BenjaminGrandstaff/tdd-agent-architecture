#!/usr/bin/env python3
"""Summarizes the runs in a folder: result, stop, attempts and tokens per run.
    python tools/summary.py runs"""
import json
import sys
from pathlib import Path

rows = []
for run in sorted(p for p in Path(sys.argv[1] if len(sys.argv) > 1 else "runs").iterdir() if p.is_dir()):
    grade = json.loads((run / "12-grade.json").read_text()) if (run / "12-grade.json").exists() else {}
    usage = [json.loads(l) for l in (run / "usage.jsonl").read_text().splitlines()] if (run / "usage.jsonl").exists() else []
    tokens = sum(u["input_tokens"] + u["cache_write_tokens"] + u["cache_read_tokens"] + u["output_tokens"] for u in usage)
    result = "pass" if grade.get("passed") else ("fail" if grade else "error")
    rows.append((run.name, result, grade.get("stopped_at") or "-", len(usage), tokens))
print(f"{'run':28} {'result':6} {'stopped at':12} {'calls':>5} {'tokens':>8}")
for r in rows:
    print(f"{r[0]:28} {r[1]:6} {r[2]:12} {r[3]:5} {r[4]:8}")
print(f"{sum(r[1] == 'pass' for r in rows)} of {len(rows)} passed")

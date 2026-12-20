"""Step 10: review. Code checks the finished change, then the reviewer agent compares it
with the criteria. Code turns both into the verdict; a failed review stops the run."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

from . import agents, checks, llm
from .core import StepError, trim
from .repo import build, run_tests

MAX_HUNKS = 25          # each untested-change check is one build and suite run
DIFF_LINES = 1200       # diff lines in the reviewer's packet

REVIEWER = """You review a finished change made test-first for a change request (CR).
You get the CR, its numbered acceptance criteria, the planned tests with what happened to
each, the diff (source and tests), and the results of code checks.

Judge against the criteria, not against taste or style:
- For each criterion, name the tests (by id) whose assertions actually check it. A test
  covers a criterion only if it would fail if that criterion were not met. Say covered
  false, with a note, if no test really checks it, even if the plan claims one does.
  Code has run each new-behavior test against the original source: fails_without_change
  true is a fact, so never argue that such a test passed before the change. Judge only
  whether its assertions check what the criterion asks.
- List as unrequested any behavior the diff adds or changes that no criterion asks for
  and that is not needed to meet one (a new option, a changed default, an extra output).
  Do not list refactors with no behavior change, or tests. A small fallback for a case
  the CR never mentions (a library call returning nothing, an empty list) is not
  unrequested behavior: mention it in the summary instead.
- The code checks list "untested changes": parts of the source diff that, undone one at a
  time, leave every test passing. Decide each, by its number:
  - "no_behavior": it changes no behavior (a comment, formatting, a name, a log line).
  - "needed": a criterion asks for it, but no test can see it (say which and why).
  - "unrequested": behavior no criterion asks for.
  - "needs_test": behavior a criterion asks for that a test could and should check.
Reply with the JSON only."""


def review_schema(n_untested):
    return {
        "type": "object", "additionalProperties": False,
        "required": ["criteria", "unrequested_changes", "untested", "summary"],
        "properties": {
            "criteria": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["criterion", "covered", "by_tests", "note"],
                "properties": {"criterion": {"type": "string"}, "covered": {"type": "boolean"},
                               "by_tests": {"type": "array", "items": {"type": "string"}},
                               "note": {"type": "string"}}}},
            "unrequested_changes": {"type": "array", "items": {"type": "string"}},
            "untested": {"type": "array", "maxItems": n_untested, "items": {
                "type": "object", "additionalProperties": False,
                "required": ["change", "kind", "why"],
                "properties": {"change": {"type": "integer"},
                               "kind": {"enum": ["no_behavior", "needed", "unrequested", "needs_test"]},
                               "why": {"type": "string"}}}},
            "summary": {"type": "string"}}}


def base_commit(run):
    case = json.loads((Path(run.read("00-run.json")["case_dir"]) / "case.json").read_text())
    return case["commit"]


def prefix(run):
    sub = run.read("00-run.json")["subdir"]
    return f"{sub}/" if sub else ""


def source_files(run):
    """Source files the run changed: every changed file that is not a test."""
    pre = prefix(run)
    changed = run.git("diff", "--name-only", base_commit(run), "HEAD").split()
    return [f[len(pre):] for f in changed if f.startswith(pre) and not checks.is_test_file(run, f[len(pre):])]


def hunks(run, files):
    """The source diff as separate hunks (no context), each a patch of its own. A hunk that
    only declares a test module (pipeline glue) is left out."""
    pre = prefix(run)
    out = []
    for f in files:
        diff = run.git("diff", "-U0", base_commit(run), "HEAD", "--", pre + f)
        header, body = diff.split("\n@@", 1) if "\n@@" in diff else (diff, "")
        header = header + "\n"
        for h in re.split(r"\n(?=@@)", "@@" + body) if body else []:
            lines = h.splitlines()
            added = [l[1:].strip() for l in lines[1:] if l.startswith("+")]
            removed = [l for l in lines[1:] if l.startswith("-")]
            if not removed and [a for a in added if a] == checks.MOD_TESTS:
                continue
            out.append({"file": f, "header": header, "hunk": h.rstrip("\n") + "\n",
                        "lines": lines[0].split("@@")[1].strip()})
    return out


def suite_passes(run):
    ok, _ = build(run)
    if not ok:
        return False
    suite = run_tests(run)
    return suite["exit_code"] == 0 and bool(suite["tests"]) and all(
        t["outcome"] == "passed" for t in suite["tests"])


def untested_changes(run, parts):
    """Undoes each part of the source diff on its own and runs the suite. A part whose
    undoing leaves every test passing is untested: no test needs it."""
    found = []
    for i, part in enumerate(parts[:MAX_HUNKS]):
        with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False) as p:
            p.write(part["header"] + part["hunk"])
        undo = subprocess.run(["git", "-C", str(run.work), "apply", "-R", "--unidiff-zero", p.name],
                              capture_output=True, text=True)
        Path(p.name).unlink()
        if undo.returncode != 0:
            continue                    # overlaps another part; judged with it
        try:
            if suite_passes(run):
                found.append({"file": part["file"], "lines": part["lines"], "diff": trim(part["hunk"], 1500)})
        finally:
            run.git("checkout", "-q", "--", ".")
    return found


def code_checks(run):
    pre = prefix(run)
    log = run.read("09-attempts.json") if run.file("09-attempts.json").exists() else {}
    plan = run.read("06-test-plan.json")["tests"]
    files = source_files(run)

    greens = [l.split()[0] for l in run.git("log", "--format=%H %s", f"{base_commit(run)}..HEAD").splitlines()
              if l.split(" ", 1)[1].startswith(("feat:", "refactor:"))]
    touched = sorted({f for g in greens for f in run.git("show", "--name-only", "--format=", g).split()
                      if f.startswith(pre) and checks.is_test_file(run, f[len(pre):])})
    allowed = set()
    for t in plan:
        allowed |= set(agents.surface(run, t))
    outside = [f for f in files if f not in allowed and not checks.only_declares_tests(run, f)]
    proof = run.read("09-proof.json") if run.file("09-proof.json").exists() else {}
    dropped = [tid for tid, e in log.items() if e.get("outcome") == "dropped"]

    parts = hunks(run, files)
    return {"suite_passes": suite_passes(run),
            "tests_untouched_by_green": not touched,
            "test_files_changed_by_green": touched,
            "files_outside_surface": outside,
            "source_changes": len(parts),
            "untested_changes": untested_changes(run, parts),
            "unproven_criteria": proof.get("unproven", []),
            "dropped_guards": dropped}


def packet(run, results):
    cr = run.read("01-cr.json")
    criteria = run.read("04-criteria.json")
    log = run.read("09-attempts.json") if run.file("09-attempts.json").exists() else {}
    original = (run.read("09-proof.json")["on_original_source"]
                if run.file("09-proof.json").exists() else {})

    def entry(t):
        e = {"id": t["id"], "criterion": t["criterion"], "kind": t["kind"], "file": t["file"],
             "asserts": t["asserts"], "outcome": log.get(t["id"], {}).get("outcome", "?")}
        if t["kind"] == "new_behavior":
            e["fails_without_change"] = (e["outcome"] == "red"
                                         or original.get(t["id"], {}).get("outcome") == "failed")
        return e
    tests = [entry(t) for t in run.read("06-test-plan.json")["tests"]]
    diff = run.git("diff", base_commit(run), "HEAD", "--", prefix(run) or ".")
    lines = diff.splitlines()
    if len(lines) > DIFF_LINES:
        diff = "\n".join(lines[:DIFF_LINES]) + f"\n... ({len(lines) - DIFF_LINES} more diff lines)"
    untested = "\n".join(f"[{i}] {u['file']} {u['lines']}\n{u['diff']}"
                         for i, u in enumerate(results["untested_changes"])) or "(none)"
    shown = {k: v for k, v in results.items() if k != "untested_changes"}
    return (f"Change request: {cr['title']}\n{cr['body']}\n\n"
            f"Acceptance criteria\n{json.dumps(criteria['criteria'], indent=2)}\n\n"
            f"Planned tests and what happened to each (red: failed when written, then made to "
            f"pass; already_passing: passed when written, because an earlier test's change had "
            f"already made it pass; guard: protects existing behavior; dropped: a guard that "
            f"could not be written; fails_without_change: code ran the final test against the "
            f"original source, and it fails there)\n{json.dumps(tests, indent=2)}\n\n"
            f"Code checks\n{json.dumps(shown, indent=2)}\n\n"
            f"Untested changes\n{untested}\n\n"
            f"Diff\n{diff}\n")


def check_reply(run, reply, results):
    ids = {t["id"] for t in run.read("06-test-plan.json")["tests"]}
    want = [c["id"] for c in run.read("04-criteria.json")["criteria"]]
    got = [c["criterion"] for c in reply["criteria"]]
    problems = []
    if sorted(got) != sorted(want):
        problems.append(f"give each criterion exactly once: {', '.join(want)} (got {', '.join(got)})")
    for c in reply["criteria"]:
        unknown = [t for t in c["by_tests"] if t not in ids]
        if unknown:
            problems.append(f"{c['criterion']}: no planned test {', '.join(unknown)}")
        if c["covered"] and not c["by_tests"]:
            problems.append(f"{c['criterion']}: covered, but by no test")
    n = len(results["untested_changes"])
    decided = sorted(u["change"] for u in reply["untested"])
    if decided != list(range(n)):
        problems.append(f"decide each untested change exactly once, numbers 0 to {n - 1}" if n
                        else "there are no untested changes; leave untested empty")
    return problems


def verdict(results, reply):
    reasons = []
    if not results["suite_passes"]:
        reasons.append("the suite does not pass")
    if not results["tests_untouched_by_green"]:
        reasons.append("a green or refactor step changed tests: " + ", ".join(results["test_files_changed_by_green"]))
    if results["files_outside_surface"]:
        reasons.append("files changed outside the change surface: " + ", ".join(results["files_outside_surface"]))
    for c in reply["criteria"]:
        if not c["covered"]:
            reasons.append(f"{c['criterion']} is not covered by a test: {c['note']}")
    for u in reply["unrequested_changes"]:
        reasons.append(f"unrequested: {u}")
    for u in reply["untested"]:
        if u["kind"] in ("unrequested", "needs_test"):
            part = results["untested_changes"][u["change"]]
            reasons.append(f"untested change in {part['file']} ({u['kind']}): {u['why']}")
    return reasons


def review(run, reply=None):
    """Writes 10-review.json. reply stands in for the agent (replay and tests)."""
    results = code_checks(run)
    print(f"  review checks: suite {'passes' if results['suite_passes'] else 'FAILS'}, "
          f"{len(results['untested_changes'])} of {results['source_changes']} source changes untested")
    if reply is None:
        retry = ""
        for attempt in range(1, agents.MAX_ATTEMPTS + 1):
            reply = llm.call(run, "reviewer", REVIEWER, "Review the change." + retry,
                             review_schema(len(results["untested_changes"])), f"attempt {attempt}",
                             shared=packet(run, results), attempt=attempt)
            problems = check_reply(run, reply, results)
            if not problems:
                break
            print(f"  review attempt {attempt} rejected: {'; '.join(problems)}")
            retry = "\n\nYour last review was rejected:\n- " + "\n- ".join(problems) + "\n"
        else:
            raise StepError("reviewer: no acceptable review after "
                            f"{agents.MAX_ATTEMPTS} attempts: {'; '.join(problems)}")
    elif problems := check_reply(run, reply, results):
        raise StepError("replayed review: " + "; ".join(problems))
    reasons = verdict(results, reply)
    out = {"checks": results, "criteria": reply["criteria"],
           "unrequested_changes": reply["unrequested_changes"], "untested": reply["untested"],
           "verdict": "fail" if reasons else "pass", "reasons": reasons, "summary": reply["summary"]}
    run.write("10-review.json", out, "review")
    print(f"  review {out['verdict']}" + (": " + "; ".join(reasons) if reasons else ""))
    if reasons:
        raise StepError("review failed: " + "; ".join(reasons), code=2)
    return out

"""The test writer and implementer agents, and the red/green loop that drives them.
Each agent gets one packet built by code and returns edits as JSON; code applies the edits,
enforces which files each agent may touch, and judges the result with the checks."""
import json
from pathlib import Path

from . import checks, grade, llm, repo, replay
from .core import StepError, trim

MAX_ATTEMPTS = 3

EDITS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["edits", "note"],
    "properties": {
        "edits": {"type": "array", "minItems": 1, "items": {
            "type": "object", "additionalProperties": False, "required": ["path", "old", "new"],
            "properties": {
                "path": {"type": "string", "description": "File path exactly as given in the packet"},
                "old": {"type": "string", "description": "Exact text to replace; must occur once in the file"},
                "new": {"type": "string", "description": "Replacement text"}}}},
        "note": {"type": "string", "description": "One sentence: what you changed and why"},
    },
}

TEST_WRITER = """You are the test writer in a test-driven development pipeline.
You write exactly one planned test into an existing test file, following that file's style.
The test must fail today for the planned reason: on its assertion, or because a symbol it
calls does not exist yet. It must not fail for a syntax, include or setup error.
Write only the planned test. Do not change anything else in the file, and never change
source code. You cannot run anything; the pipeline builds and runs your test and tells you
if it is rejected. Reply with edits: each replaces an exact piece of text that occurs once
in the file with new text."""

IMPLEMENTER = """You are the implementer in a test-driven development pipeline.
A test is failing. Change the source code so it passes, with the least code that does it,
while keeping every other test passing. Do not add features the test does not need.
You may only edit the source files given to you; never edit tests. You cannot run
anything; the pipeline builds and runs the whole test suite and tells you if your change
is rejected. Reply with edits: each replaces an exact piece of text that occurs once in a
file with new text."""


class EditError(StepError):
    pass


def file_block(run, path):
    text = (run.work / run.read("00-run.json")["subdir"] / path).read_text()
    return f"--- {path} ---\n{text}--- end of {path} ---\n"


def apply_edits(run, edits, allowed):
    root = run.work / run.read("00-run.json")["subdir"]
    for e in edits:
        if e["path"] not in allowed:
            raise EditError(f"you may only edit {', '.join(sorted(allowed))}, not {e['path']}")
        path = root / e["path"]
        text = path.read_text()
        count = text.count(e["old"]) if e["old"] else 0
        if count != 1:
            raise EditError(f"the text to replace in {e['path']} occurs {count} times, not once: "
                            f"{e['old'][:200]!r}")
        path.write_text(text.replace(e["old"], e["new"], 1))


def feedback(run, name, reason):
    """The rejected attempt's reason and trimmed output, for the next attempt."""
    out = ""
    if run.file(name).exists():
        rec = run.read(name)
        out = rec.get("build", {}).get("output") or rec.get("output", "")
    return f"Your previous attempt was rejected: {reason}\n" + (f"Output:\n{trim(out, 3000)}\n" if out else "")


def signatures(run, names):
    syms = run.read("02-repo-map.json")["symbols"]
    lines = sorted({f"{s['signature']}    // {s['file']}:{s['line']}" for s in syms if s["name"] in names})
    return "\n".join(lines) or "(none found: the symbol is new)"


def surface(run, test):
    """Source files the implementer may edit: those the test map ties to the test's target."""
    target = checks.target_for(run, test["file"])
    return sorted(m["source"] for m in run.read("02-repo-map.json")["test_map"] if target in m["tests"])


def write_test(run, test, retry):
    packet = (f"Planned test\n{json.dumps(test, indent=2)}\n\n"
              f"Signatures of the code under test\n{signatures(run, test.get('symbols', []))}\n\n"
              f"The test file, which is also your style example\n{file_block(run, test['file'])}\n"
              + (f"\n{retry}" if retry else ""))
    reply = llm.call(run, "test-writer", TEST_WRITER, packet, EDITS_SCHEMA, test["id"])
    apply_edits(run, reply["edits"], {test["file"]})


def implement(run, test, retry):
    files = surface(run, test)
    red = run.read(f"07-red/{test['id']}.json")
    failure = red.get("build", {}).get("output") or red.get("output", "")
    packet = (f"The failing test: {test['name']} ({test['id']})\nIt checks: {test['asserts']}\n\n"
              f"{file_block(run, test['file'])}\n"
              f"Why it fails now\n{trim(failure, 3000)}\n\n"
              f"Source files you may edit\n" + "".join(file_block(run, f) for f in files)
              + (f"\n{retry}" if retry else ""))
    reply = llm.call(run, "implementer", IMPLEMENTER, packet, EDITS_SCHEMA, test["id"])
    apply_edits(run, reply["edits"], set(files))


def reset(run):
    run.git("reset", "-q", "--hard")
    run.git("clean", "-qfd")


def attempt(run, do, check, name):
    """One agent attempt and its check. Returns None if accepted, or feedback for a retry."""
    reset(run)
    run.file(name).unlink(missing_ok=True)
    try:
        do()
    except EditError as e:
        return f"Your previous attempt was rejected: {e}\n"
    try:
        check()
        return None
    except StepError as e:
        return feedback(run, name, e)


def red_green(run, test, log):
    """Steps 7 and 8 for one planned test, with attempts and back_to_red."""
    tid = test["id"]
    red_tries = green_tries = 0
    red_retry = None
    while True:
        while True:                                   # red
            red_tries += 1
            red_retry = attempt(run, lambda: write_test(run, test, red_retry),
                                lambda: checks.check_red(run, tid), f"07-red/{tid}.json")
            if red_retry is None:
                break
            print(f"  red    {tid}: attempt {red_tries} rejected")
            if red_tries >= MAX_ATTEMPTS:
                raise StepError(f"{tid}: no acceptable test after {red_tries} attempts")
        outcome = run.read(f"07-red/{tid}.json")["verdict"]["outcome"]
        print(f"  red    {tid}: {outcome} (attempt {red_tries})")
        log[tid] = {"red_attempts": red_tries, "outcome": outcome, "green_attempts": 0}
        if outcome != "red":
            return
        green_retry = None
        while True:                                   # green
            green_tries += 1
            green_retry = attempt(run, lambda: implement(run, test, green_retry),
                                  lambda: checks.check_green(run, tid), f"08-green/{tid}.json")
            log[tid]["green_attempts"] = green_tries
            if green_retry is None:
                print(f"  green  {tid}: passes (attempt {green_tries})")
                return
            verdict = run.read(f"08-green/{tid}.json")["verdict"] if run.file(f"08-green/{tid}.json").exists() else {}
            if verdict.get("outcome") == "back_to_red":
                print(f"  green  {tid}: the test does not compile; back to the test writer")
                green_tries -= 1                      # not the implementer's fault
                reset(run)
                run.git("reset", "-q", "--hard", "HEAD~1")    # drop the red commit
                red_retry = green_retry
                break
            print(f"  green  {tid}: attempt {green_tries} rejected")
            if green_tries >= MAX_ATTEMPTS:
                raise StepError(f"{tid}: still failing after {green_tries} attempts")
        if red_tries >= MAX_ATTEMPTS:
            raise StepError(f"{tid}: no test that compiles after {red_tries} attempts")


def run_case(run, case_dir):
    """Every step for a case. The analyst and planner are still replayed; the test writer
    and implementer are real agents."""
    replay_dir = Path(case_dir) / "replay"
    repo.intake(run, case_dir)
    repo.repo_map(run)
    repo.baseline(run)
    replay.copy_step(run, replay_dir, "04-criteria.json", "criteria")
    replay.copy_step(run, replay_dir, "06-test-plan.json", "test-plan")
    log = {}
    try:
        for test in run.read("06-test-plan.json")["tests"]:
            red_green(run, test, log)
    finally:
        reset(run)
        run.write("09-attempts.json", log)
    return grade.grade(run)

"""The test writer and implementer agents, and the red/green loop that drives them.
Each agent gets one packet built by code and returns edits as JSON; code applies the edits,
enforces which files each agent may touch, and judges the result with the checks."""
import json
from pathlib import Path

from . import checks, grade, llm, repo, replay
from .repo import covers as repo_covers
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
If the test file does not exist yet, create it, using the test setup you are shown.
The test must fail today for the planned reason: on its assertion, or because a symbol or
command it uses does not exist yet. It must not fail for a syntax, include or setup error.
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
    full = run.work / run.read("00-run.json")["subdir"] / path
    if not full.exists():
        return (f"--- {path} ---\n(new file: it does not exist yet. Create it with one edit whose "
                f"old text is empty and whose new text is the whole file.)\n--- end of {path} ---\n")
    return f"--- {path} ---\n{full.read_text()}--- end of {path} ---\n"


def apply_edits(run, edits, allowed):
    root = run.work / run.read("00-run.json")["subdir"]
    for e in edits:
        if e["path"] not in allowed:
            raise EditError(f"you may only edit {', '.join(sorted(allowed))}, not {e['path']}")
        path = root / e["path"]
        if not path.exists():
            if e["old"]:
                raise EditError(f"{e['path']} does not exist; to create it, give empty old text")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(e["new"])
            continue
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


def signatures(run, test):
    """Signatures of the planned symbols, and of everything in the files the test covers."""
    syms = run.read("02-repo-map.json")["symbols"]
    files = set(surface(run, test))
    keep = [s for s in syms if s["name"] in test.get("symbols", []) or s["file"] in files]
    lines = [f"{s['file']}:{s['line']}: {s['signature']}" for s in keep]
    return "\n".join(dict.fromkeys(lines)) or "(none found: the symbols are new)"


def surface(run, test):
    """Files the implementer may edit: those the test file covers, by name. That includes
    non-code files with the same name, such as win-agent-scaler.env beside
    win-agent-scaler.py, since a change often has to document a setting there."""
    repo = run.read("02-repo-map.json")
    return sorted(f for f in repo["files"]
                  if repo_covers(f, test["file"]) and not checks.is_test_file(run, f))


def style_examples(run, test):
    """The planned test file if it exists; otherwise the other files in its folder."""
    repo = run.read("02-repo-map.json")
    root = run.work / repo["subdir"]
    if (root / test["file"]).exists():
        return file_block(run, test["file"])
    folder = str(Path(test["file"]).parent)
    others = [f for f in repo["files"] if str(Path(f).parent) == folder and f.endswith(".py")]
    return ("Other files in the test folder: the test setup, and examples of the style\n"
            + "".join(file_block(run, f) for f in others) + "\nThe file to write the test in\n"
            + file_block(run, test["file"]))


def write_test(run, test, retry):
    packet = (f"Planned test\n{json.dumps(test, indent=2)}\n\n"
              f"Signatures in the code under test\n{signatures(run, test)}\n\n"
              f"{style_examples(run, test)}\n"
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
        result = None
    except StepError as e:
        result = feedback(run, name, e)
    keep_attempt(run, name)
    return result


def keep_attempt(run, name):
    """Keeps each attempt's record (07-red/<id>.1.json, .2.json ...), since the next
    attempt overwrites <id>.json."""
    path = run.file(name)
    if path.exists():
        n = len(list(path.parent.glob(f"{path.stem}.*.json"))) + 1
        path.with_name(f"{path.stem}.{n}.json").write_text(path.read_text())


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


STEPS = ["intake", "repo-map", "baseline", "analyze", "plan", "red-green"]


def run_case(run, case_dir, replay_plan=False, replay_criteria=False):
    """Every step for a case, with the analyst, test planner, test writer and implementer
    as real agents (the replay flags use the case's hand-written criteria or plan).
    A step that stops for a person (exit 2) ends the run with 11-stop.json, which grading
    compares with the case's expected stop."""
    from . import analyst, planner
    replay_dir = Path(case_dir) / "replay"
    step = "intake"
    try:
        repo.intake(run, case_dir)
        step = "repo-map"
        repo.repo_map(run)
        step = "baseline"
        repo.baseline(run)
        step = "analyze"
        if replay_criteria:
            replay.copy_step(run, replay_dir, "04-criteria.json", "criteria")
        else:
            analyst.analyze(run)
        step = "plan"
        if replay_plan:
            replay.copy_step(run, replay_dir, "06-test-plan.json", "test-plan")
        else:
            planner.plan_tests(run)
        step = "red-green"
        log = {}
        try:
            for test in run.read("06-test-plan.json")["tests"]:
                red_green(run, test, log)
        finally:
            reset(run)
            run.write("09-attempts.json", log)
        if not any(entry["outcome"] == "red" for entry in log.values()):
            step = "already-met"
            raise StepError("every planned test passes without any change: the CR looks "
                            "already met", code=2)
    except StepError as e:
        if e.code != 2:
            raise
        run.write("11-stop.json", {"step": step, "reason": str(e)})
        print(f"  stop   at {step}: {e}")
    return grade.grade(run)

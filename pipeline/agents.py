"""The test writer and implementer agents, and the red/green loop that drives them.
Each agent gets one packet built by code and returns edits as JSON; code applies the edits,
enforces which files each agent may touch, and judges the result with the checks."""
import json
import re
from pathlib import Path

from . import checks, grade, llm, locator, repo, replay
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
Assert exactly what the plan's asserts says, no weaker: where it gives an exact value or
string, compare with that whole value, not a prefix, substring or pattern of it.
Write only the planned test. Do not change anything else in the file, and never change
source code. Use the provided definitions and existing example fixtures to construct valid
inputs. For integration tests use public APIs, and adapt any crate-local imports in examples.
You cannot run anything; the pipeline builds and runs your test and tells you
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
    located = locator.surface_files(run)
    if located:
        return located
    repo = run.read("02-repo-map.json")
    by_name = {f for f in repo["files"] if repo_covers(f, test["file"]) and not checks.is_test_file(run, f)}
    return sorted(by_name)


MAX_EXCERPT = 250       # lines of excerpts from one large file


def source_block(run, path):
    """A file for the implementer: whole if short; else excerpts around the symbols the
    locator named in it, with line numbers removed so edits can quote them exactly."""
    root = run.work / run.read("00-run.json")["subdir"]
    full = root / path
    if not full.exists():
        return file_block(run, path)
    lines = full.read_text().splitlines()
    symbols = locator.surface_symbols(run, path)
    if len(lines) <= locator.LARGE_FILE or not symbols:
        return file_block(run, path)
    def matches(names):
        pattern = re.compile(r"\b(" + "|".join(map(re.escape, names)) + r")\b")
        return [i for i, line in enumerate(lines) if pattern.search(line)]
    hits = matches(symbols)
    if not hits:
        # The named symbol is not in the file (a guess, or a method found elsewhere): use the
        # code names in the locator's reasons for this file, then the CR's
        reasons = " ".join(c["reason"] for c in run.read("05-change-surface.json")["changes"] if c["file"] == path)
        names = [n for n in locator.terms(reasons) if "." not in n] + \
                [n.split(".")[-1] for n in locator.terms(reasons) if "." in n]
        hits = matches(names) if names else []
        if not hits:
            hits = matches(locator.terms(run.read("01-cr.json")["body"]))
        symbols = names or symbols
    keep = sorted({n for i in hits for n in range(max(0, i - 25), min(len(lines), i + 26))})
    if not keep:
        return file_block(run, path)
    if len(keep) > MAX_EXCERPT:
        # Too many matches: narrower windows, first matches first
        keep = sorted({n for i in hits for n in range(max(0, i - 8), min(len(lines), i + 9))})[:MAX_EXCERPT]
    out, last = [], -2
    for n in keep:
        if n != last + 1:
            out.append(f"[... lines {n + 1}-... of {len(lines)}; excerpt around {', '.join(symbols)} ...]")
        out.append(lines[n])
        last = n
    return f"--- {path} (excerpts) ---\n" + "\n".join(out) + f"\n--- end of {path} ---\n"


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


def definition(lines, start, python):
    """The source of a definition starting at line index start: to its closing brace, or for
    Python to the end of its indented block. At most 80 lines."""
    out, depth, opened = [], 0, False
    indent = len(lines[start]) - len(lines[start].lstrip())
    for i in range(start, min(len(lines), start + 80)):
        line = lines[i]
        if python:
            if i > start and line.strip() and len(line) - len(line.lstrip()) <= indent:
                break
        out.append(line)
        if not python:
            depth += line.count("{") - line.count("}")
            opened = opened or "{" in line
            if (opened and depth <= 0) or (not opened and line.rstrip().endswith(";")):
                break
    return "\n".join(out)


def test_names(test):
    text = " ".join([test.get("inputs", ""), test["asserts"], " ".join(test.get("symbols", []))])
    return set(locator.terms(text)) | set(re.findall(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)*\b", text)) \
        | set(re.findall(r"\b[a-z_][a-z0-9_]{2,}(?=\()", text))


def definitions(run, test, limit=12):
    """Source of the types and functions the planned test names."""
    repo = run.read("02-repo-map.json")
    root = run.work / repo["subdir"]
    names = test_names(test)
    picked = [s for s in repo["symbols"] if s["name"] in names and s["kind"] in ("type", "function", "method", "constant")]
    blocks, seen = [], set()
    for s in sorted(picked, key=lambda s: (s["kind"] != "type", s["file"], s["line"])):
        key = (s["file"], s["line"])
        if key in seen or len(blocks) >= limit:
            continue
        seen.add(key)
        lines = (root / s["file"]).read_text().splitlines()
        blocks.append(f"--- {s['file']}:{s['line']} ({s['name']}) ---\n"
                      + definition(lines, s["line"] - 1, s["file"].endswith(".py") or "." not in Path(s["file"]).name))
    return "\n".join(blocks) or "(none found)"


def rust_test_examples(run, test):
    """A few existing Rust fixtures that use the same types or functions as the test."""
    repo = run.read("02-repo-map.json")
    if repo["framework"] != "cargo":
        return ""
    names = test_names(test) & {s["name"] for s in repo["symbols"]}
    if not names:
        return ""
    alternatives = "|".join(map(re.escape, sorted(names)))
    uses = re.compile(r"\b(" + alternatives + r")\s*(?=::|\{|\()")
    returns = re.compile(r"->\s*(?:" + alternatives + r")\b")
    function = re.compile(r"^(?:pub(?:\([^)]*\))? )?fn \w+")
    root = run.work / repo["subdir"]
    paths = sorted({f for target in repo["test_targets"] for f in target["files"]})
    examples = []
    for path in paths:
        if path == test["file"]:
            continue
        lines = (root / path).read_text().splitlines()
        for i, line in enumerate(lines):
            if function.match(line):
                body = definition(lines, i, python=False)
                matches = set(uses.findall(body))
                if matches:
                    examples.append((not returns.search(line), -len(matches), path, i + 1, body))
    if not examples:
        return ""
    return "\nExisting Rust test and fixture examples\n" + "\n\n".join(
        f"--- {path}:{line} ---\n{body}" for _, _, path, line, body in sorted(examples)[:4]
    ) + "\n"


def import_note(run):
    name = run.read("02-repo-map.json").get("import_name")
    return f"Tests import the code under test as `{name}` (for example `use {name}::...`).\n\n" if name else ""


def plan_as_one_test(run, test):
    """The names of every planned test in the same file, as one test: context built from it
    is the same for each of them, so later calls read it from the model's prompt cache."""
    same = [t for t in run.read("06-test-plan.json")["tests"] if t["file"] == test["file"]] or [test]
    return {"file": test["file"],
            "symbols": sorted({s for t in same for s in t.get("symbols", [])}),
            "inputs": " ".join(t.get("inputs", "") for t in same),
            "asserts": " ".join(t["asserts"] for t in same)}


def write_test(run, test, retry, attempt=1):
    # Order matters for cost: what every test in the file shares comes first (cached after
    # the first call), then the test file as it is now, then this test
    together = plan_as_one_test(run, test)
    shared = (import_note(run)
              + f"Signatures in the code under test\n{signatures(run, together)}\n\n"
              f"Definitions of the types and functions the planned tests name\n{definitions(run, together, limit=20)}\n\n"
              f"{rust_test_examples(run, together)}")
    packet = (f"{style_examples(run, test)}\n"
              f"Planned test (write this one only)\n{json.dumps(test, indent=2)}\n"
              + (f"\n{retry}" if retry else ""))
    reply = llm.call(run, "test-writer", TEST_WRITER, packet, EDITS_SCHEMA, test["id"], shared=shared,
                     attempt=attempt)
    apply_edits(run, reply["edits"], {test["file"]})
    if run.read("02-repo-map.json")["framework"] == "cargo":
        try:
            checks.declare_test_module(run, test["file"])
        except StepError as e:
            raise EditError(str(e))


def implement(run, test, retry, attempt=1):
    files = surface(run, test)
    red = run.read(f"07-red/{test['id']}.json")
    failure = red.get("build", {}).get("output") or red.get("output", "")
    # Source first: unchanged between this test's attempts, so retries read it from cache
    shared = "Source files you may edit\n" + "".join(source_block(run, f) for f in files)
    packet = (f"{file_block(run, test['file'])}\n"
              f"The failing test: {test['name']} ({test['id']})\nIt checks: {test['asserts']}\n\n"
              f"Why it fails now\n{trim(failure, 3000)}\n"
              + (f"\n{retry}" if retry else ""))
    reply = llm.call(run, "implementer", IMPLEMENTER, packet, EDITS_SCHEMA, test["id"], shared=shared,
                     attempt=attempt)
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
            red_retry = attempt(run, lambda: write_test(run, test, red_retry, red_tries),
                                lambda: checks.check_red(run, tid), f"07-red/{tid}.json")
            if red_retry is None:
                break
            print(f"  red    {tid}: attempt {red_tries} rejected")
            if red_tries >= MAX_ATTEMPTS and test["kind"] == "guard":
                # A guard only protects existing behavior; losing one does not fail the run,
                # but it is recorded for the reviewer
                reset(run)
                log[tid] = {"red_attempts": red_tries, "outcome": "dropped", "green_attempts": 0}
                print(f"  red    {tid}: guard dropped after {red_tries} attempts")
                return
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
            green_retry = attempt(run, lambda: implement(run, test, green_retry, green_tries),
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


STEPS = ["intake", "repo-map", "baseline", "analyze", "locate", "plan", "red-green"]


def run_case(run, case_dir, replay_plan=False, replay_criteria=False, refactor=True):
    """Every step for a case, with the analyst, test planner, test writer and implementer
    as real agents (the replay flags use the case's hand-written criteria or plan).
    A step that stops for a person (exit 2) ends the run with 11-stop.json, which grading
    compares with the case's expected stop."""
    from . import analyst, planner, review
    from . import refactor as refactorer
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
        if not replay_plan:
            step = "locate"
            locator.locate(run)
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
        if refactor:
            step = "refactor"
            refactorer.refactor(run)
        step = "review"
        review.review(run)
    except StepError as e:
        if e.code != 2:
            raise
        run.write("11-stop.json", {"step": step, "reason": str(e)})
        print(f"  stop   at {step}: {e}")
    return grade.grade(run)

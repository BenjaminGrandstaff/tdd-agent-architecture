"""Step 6: the test planner agent, and the code that checks its plan.
The planner gets the CR, the criteria, the test setup and the source code; it returns an
ordered test plan. Code checks the plan before any test is written."""
import json
import re
from pathlib import Path

from . import checks, llm, locator
from .core import SCHEMAS, StepError, check
from .repo import covers

MAX_ATTEMPTS = 3
SOURCE_LIMIT = 60_000          # characters of source given in full; beyond this, signatures only

PLANNER = """You are the test planner in a test-driven development pipeline.
You turn acceptance criteria into an ordered list of tests. Other agents write each test,
then the code to make it pass, one test at a time, in your order. They see only your plan
entry, the test setup and signatures, so your plan must be exact.

For each test:
- One behavior per test. Order them simplest first, so each fix is small.
- kind "new_behavior": a test that fails today and passes once the change is made.
  kind "guard": a test that passes today and protects existing behavior the change could
  break. Add a guard for each existing behavior a criterion says must keep working.
- inputs: the exact data the test sets up, in the repo's real formats and paths, as the
  code reads them (file names, file contents, arguments). Read the source to find them;
  never guess a format.
- asserts: exactly one acceptable result. Do not allow alternatives (a regex with an
  optional part such as `#?`, "X or Y", "at least") unless the CR leaves the choice open.
  When the result goes into an existing file (settings, docs, a list), it follows how
  that file's other entries are written (active or commented out, order, format): look at
  them and say which.
- Choose inputs that rule out easy shortcuts: if a criterion says columns line up, use
  names longer than any fixed width someone might pick; if it says sorted, give the input
  unsorted.
- file: an existing test file, or a new file in the test folder named after the source it
  tests (test_<source>.py for Python, tests/<module>.rs for Rust), following the repo's
  naming. Tests can only use what the code makes public; for Rust, tests/ files see only
  the crate's public items. To test a private Rust item, use a new src/<module>/tests.rs
  (the pipeline declares it in src/<module>.rs; inside it, `use super::*;` reaches the
  module's private items), unless that module already has an inline `mod tests { }`.
- symbols: the bare names (such as greeting or list, never a signature) of the functions,
  types or commands the test uses that the change adds or changes.
- fails_today_because: for new_behavior, the exact reason it fails before the change
  (expected_failure_kind "missing_symbol" if it uses something that does not exist yet,
  otherwise "assertion"). For guards, what existing behavior it protects.
- Test behavior through the interface the CR names (its command, function or setting).
  If code is hard to test, do not invent a new function to test it through: fake what it
  reads instead (for example replace a module constant or function in the test). A new
  helper function is not new behavior.
- Never plan a test that needs the network, real services or the real clock.
Every criterion needs at least one test. Do not plan tests for things no criterion asks."""


def plan_schema():
    """The test-plan schema, without the keys only a validator uses."""
    schema = json.loads((SCHEMAS / "test-plan.schema.json").read_text())
    for key in ("$schema", "$id", "title", "description"):
        schema.pop(key, None)
    item = schema["properties"]["tests"]["items"]
    item["required"] = sorted(set(item["required"]) | {"inputs", "symbols"})
    return schema


def packet(run):
    repo = run.read("02-repo-map.json")
    cr = run.read("01-cr.json")
    root = run.work / repo["subdir"]
    tests = sorted({f for t in repo["test_targets"] for f in t["files"]} | set(repo.get("bootstrap", [])))
    sources = repo["source_files"]
    size = sum((root / f).stat().st_size for f in sources)
    parts = [
        f"Change request\n{cr['body']}\n",
        f"Acceptance criteria\n{json.dumps(run.read('04-criteria.json'), indent=2)}\n",
        f"Language: {', '.join(repo['languages'])}. Test framework: {repo['framework']}. "
        + (f"Tests import the code as `{repo['import_name']}`. " if repo.get("import_name") else "")
        + (f"New test files go in {repo['test_dir']}/.\n" if repo.get("test_dir") else "\n"),
        "Files in the repo\n" + "\n".join(repo["files"][:300]) + "\n",
    ]
    surface = locator.surface_files(run)
    parts.append(test_files(run, root, tests, surface))
    if surface:
        parts.append("Where the change goes (from the locator)\n"
                     + json.dumps(run.read("05-change-surface.json"), indent=2) + "\n")
    if size <= SOURCE_LIMIT:
        parts.append("Source files\n" + "".join(block(root, f) for f in sources))
    elif surface:
        from .agents import source_block
        parts.append("Files the change touches (excerpts of large files)\n"
                     + "".join(source_block(run, f) for f in surface if (root / f).exists())
                     + "\nSignatures in those files\n" + "\n".join(
                         f"{s['file']}:{s['line']}: {s['signature']}" for s in repo["symbols"] if s["file"] in surface))
    else:
        parts.append("Source signatures (the source is too large to include)\n"
                     + "\n".join(f"{s['file']}:{s['line']}: {s['signature']}" for s in repo["symbols"]))
    return "\n".join(parts)


TEST_BUDGET = 15000     # characters of test files beyond those that cover the change


def test_files(run, root, tests, surface):
    """The test setup and the tests of the files the change touches, in full. Other test
    files are ranked by how often they use names from those files (they show how to build
    what the new tests need) and included up to a budget; the rest are listed by name."""
    from .repo import covers
    repo = run.read("02-repo-map.json")
    tests = [f for f in tests if (root / f).exists()]
    targets = surface or repo["source_files"]
    setup = set(repo.get("bootstrap", [])) | {f for f in tests if Path(f).name in ("conftest.py", "mod.rs", "common.rs")}
    full = [f for f in tests if f in setup or any(covers(s, f) for s in targets)]
    names = {s["name"] for s in repo["symbols"] if s["file"] in targets and len(s["name"]) > 3}
    def uses(f):
        text = (root / f).read_text()
        return sum(len(re.findall(r"\b" + re.escape(n) + r"\b", text)) for n in names)
    ranked = sorted((f for f in tests if f not in full), key=lambda f: (-uses(f), (root / f).stat().st_size))
    budget, extra = TEST_BUDGET, []
    for f in ranked:
        size = (root / f).stat().st_size
        if size <= budget:
            extra.append(f)
            budget -= size
    rest = [f for f in ranked if f not in extra]
    return ("Existing test files and test setup\n" + "".join(block(root, f) for f in full + extra)
            + ("Other test files (not shown)\n" + "\n".join(rest) + "\n" if rest else ""))


def block(root, path):
    return f"--- {path} ---\n{(root / path).read_text()}--- end of {path} ---\n"


def check_plan(run, plan):
    """Code's check of the plan. Returns a list of problems; empty means accepted."""
    check(plan, "test-plan")
    repo = run.read("02-repo-map.json")
    criteria = {c["id"] for c in run.read("04-criteria.json")["criteria"]}
    problems = []
    asked = run.read("01-cr.json")["body"] + json.dumps(run.read("04-criteria.json"))
    defined = {s["name"] for s in repo["symbols"]}
    ids = [t["id"] for t in plan["tests"]]
    if len(ids) != len(set(ids)):
        problems.append("test ids must be unique")
    missing = sorted(criteria - {t["criterion"] for t in plan["tests"]})
    if missing:
        problems.append(f"no test for criteria {', '.join(missing)}")
    unknown = sorted({t["criterion"] for t in plan["tests"]} - criteria)
    if unknown:
        problems.append(f"tests name criteria that do not exist: {', '.join(unknown)}")
    for t in plan["tests"]:
        where = f"test {t['id']}"
        if not checks.is_test_file(run, t["file"]):
            problems.append(f"{where}: {t['file']} is not a test file"
                            + (f"; new test files go in {repo['test_dir']}/" if repo.get("test_dir") else ""))
            continue
        try:
            checks.target_for(run, t["file"])
        except StepError as e:
            problems.append(f"{where}: {e}")
        if (t["kind"] == "new_behavior" and not locator.surface_files(run)
                and not any(covers(s, t["file"]) for s in repo["source_files"])):
            problems.append(f"{where}: no source file matches the test file's name {t['file']}, so the "
                            f"implementer would have nothing to change (sources: {', '.join(repo['source_files'])})")
        if not t.get("inputs", "").strip():
            problems.append(f"{where}: inputs are empty")
        if t["kind"] == "new_behavior" and t.get("expected_failure_kind") == "missing_symbol" and not t.get("symbols"):
            problems.append(f"{where}: a missing_symbol test must name its symbols")
        invented = [s for s in t.get("symbols", []) if not known_name(s, asked, defined)]
        if invented:
            problems.append(f"{where}: {', '.join(invented)} is neither in the code nor asked for by the CR "
                            "or criteria; test the behavior through the interface the CR names, faking "
                            "what the code reads, instead of inventing a function to test")
    return problems


def known_name(name, asked, defined):
    """A planned symbol must exist in the code, or be named in the CR or criteria."""
    short = name.split(".")[-1].split("::")[-1]
    return short in defined or name in defined or re.search(rf"(?<![\w-]){re.escape(short)}(?![\w-])", asked)


def plan_tests(run):
    """Step 6 with the planner agent: plan, check, and retry with the problems."""
    base = packet(run)
    retry = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        plan = llm.call(run, "test-planner", PLANNER, "Plan the tests." + retry, plan_schema(),
                        f"attempt {attempt}", shared=base, attempt=attempt)
        try:
            problems = check_plan(run, plan)
        except StepError as e:
            problems = [str(e)]
        if not problems:
            run.write("06-test-plan.json", plan, "test-plan")
            print(f"  plan   {len(plan['tests'])} tests (attempt {attempt}): "
                  + ", ".join(f"{t['id']} [{t['kind']}]" for t in plan["tests"]))
            return plan
        print(f"  plan   attempt {attempt} rejected: {'; '.join(problems)}")
        retry = ("\n\nYour previous plan was rejected:\n- " + "\n- ".join(problems)
                 + f"\nYour previous plan:\n{json.dumps(plan, indent=2)}\n")
    raise StepError(f"no acceptable test plan after {MAX_ATTEMPTS} attempts")

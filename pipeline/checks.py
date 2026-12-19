"""Steps 7 and 8: the code that judges a red test and a green fix. No model involved."""
import re
from pathlib import Path

from .core import StepError, trim
from .repo import is_rust_test_module
from .repo import build, run_tests

GCC_ERROR = re.compile(r"^(?:/work/)?([^\s:]+):\d+:\d+: (?:fatal )?error: (.*)$", re.M)
RUST_ERROR = re.compile(r"^error(?:\[E\d+\])?: (.+)\n\s*--> ([^:\n]+):\d+:\d+", re.M)


def compiler_errors(output):
    """(file, message) for each compiler error: GCC/Clang and rustc formats."""
    return GCC_ERROR.findall(output) + [(f, m) for m, f in RUST_ERROR.findall(output)]
SYNTAX_HINTS = ("expected ", "stray ", "missing terminating", "unterminated", "before '", "at end of input")


def planned_test(run, test_id):
    plan = run.read("06-test-plan.json")
    test = next((t for t in plan["tests"] if t["id"] == test_id), None)
    if test is None:
        raise StepError(f"{test_id} is not in the test plan")
    return test


def target_for(run, path):
    repo = run.read("02-repo-map.json")
    target = next((t["id"] for t in repo["test_targets"] if path in t["files"]), None)
    if target is None and repo["framework"] == "cargo" and path.startswith("src/") and is_new_test_file(repo, path):
        target = "lib"                      # an inline test module runs with the library's tests
    if target is None and repo["framework"] in ("pytest", "cargo") and is_new_test_file(repo, path):
        target = path                       # a new test file is its own target
    if target is None:
        raise StepError(f"no test target runs {path}; the plan must use a test file")
    return target


def is_new_test_file(repo, path):
    p = Path(path)
    if repo["framework"] == "cargo" and path.startswith("src/") and is_rust_test_module(path):
        return True
    if repo.get("test_dir") is None or str(p.parent) != repo["test_dir"]:
        return False
    if repo["framework"] == "cargo":
        return p.suffix == ".rs"            # each tests/<name>.rs is its own test target
    return p.name.startswith("test_") and p.suffix == ".py"


def error_files(run, errors):
    """Compiler paths, made relative to the case's subfolder like every other path."""
    subdir = run.read("00-run.json")["subdir"]
    prefix = f"{subdir}/" if subdir else ""
    return sorted({f.removeprefix("./").removeprefix(prefix) for f, _ in errors})


def classify_build_failure(run, output, test):
    """Why the build failed: on the planned symbol in the planned file, or something else."""
    errors = compiler_errors(output)
    files = error_files(run, errors)
    messages = [m for _, m in errors]
    if not errors:
        kind = "other"
    elif any(h in m for m in messages for h in SYNTAX_HINTS):
        kind = "syntax"
    elif any("No such file" in m for m in messages):
        kind = "import"
    elif files == [test["file"]] and all(any(s in m for s in test.get("symbols", [])) for m in messages):
        kind = "missing_symbol"
    else:
        kind = "other"
    return {"ok": False, "failure_kind": kind, "error_files": files, "output": trim(output)}


def changed_files(run):
    """Files changed in the working copy since the last commit, relative to the subfolder."""
    prefix = run.read("00-run.json")["subdir"]
    out = run.git("status", "--porcelain", "--untracked-files=all")
    paths = [line[3:] for line in out.splitlines()]
    return [p.removeprefix(prefix + "/") if prefix else p for p in paths]


def is_test_file(run, path):
    """Test files: those test targets are built from, and anything in the test folder."""
    repo = run.read("02-repo-map.json")
    if any(path in t["files"] for t in repo["test_targets"]) or path in repo.get("bootstrap", []):
        return True
    if repo["framework"] == "cargo" and path.startswith("src/") and is_rust_test_module(path):
        return True
    return repo.get("test_dir") is not None and path.startswith(repo["test_dir"] + "/")


def commit(run, message):
    run.git("add", "-A")
    run.git("commit", "-q", "-m", message)
    return run.git("rev-parse", "HEAD").strip()


def record(run, name, test_id, result, build_info, accepted, outcome, reason):
    data = {"test_id": test_id, "command": result.get("command", "build"),
            "exit_code": result.get("exit_code", 1), "tests": result.get("tests", []),
            "build": build_info, "verdict": {"accepted": accepted, "outcome": outcome, "reason": reason}}
    if result.get("output"):
        data["output"] = trim(result["output"])
    run.write(name, data, "test-run")
    return data


def red_failure(test, result):
    """Does a failing test fail for the planned reason? Frameworks that report why (pytest)
    are checked; CTest reports only pass or fail."""
    kind = result.get("failure_kind")
    if kind is None or kind == "assertion":
        return True, "red", "fails as planned" if kind is None else "fails on its assertion as planned"
    text = result.get("output", "")
    named = [s for s in test.get("symbols", []) if re.search(rf"\b{re.escape(s)}\b", text)]
    if kind in ("other", "import") and named:
        return True, "red", f"fails because {', '.join(named)} does not exist yet, as planned"
    return False, "red", f"fails for the wrong reason ({kind}), not on an assertion or a planned symbol"


MOD_TESTS = ["#[cfg(test)]", "mod tests;"]


def declare_test_module(run, path):
    """For a new src/<module>/tests.rs, adds `#[cfg(test)] mod tests;` to src/<module>.rs,
    as the repo's own modules do. Pipeline glue, not a source change."""
    root = run.work / run.read("00-run.json")["subdir"]
    p = Path(path)
    if p.name != "tests.rs":
        return None
    parent = root / p.parent.with_suffix(".rs")
    if not parent.exists():
        parent = root / p.parent / "mod.rs"
    if not parent.exists():
        raise StepError(f"{path}: no parent module {p.parent}.rs to declare it in")
    text = parent.read_text()
    if re.search(r"^\s*(pub\s+)?mod\s+tests\b", text, re.M):
        if re.search(r"^\s*mod\s+tests\s*\{", text, re.M):
            raise StepError(f"{parent.relative_to(root)} already has an inline tests module; "
                            "add the test there is not possible, so use tests/ instead")
        return None
    parent.write_text(text.rstrip("\n") + "\n\n" + "\n".join(MOD_TESTS) + "\n")
    return str(parent.relative_to(root))


def only_declares_tests(run, path):
    """True if a source file's only change is the test module declaration."""
    prefix = run.read("00-run.json")["subdir"]
    diff = run.git("diff", "-U0", "--", f"{prefix}/{path}" if prefix else path)
    added = [l[1:].strip() for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
    removed = [l for l in diff.splitlines() if l.startswith("-") and not l.startswith("---")]
    return bool(added) and not removed and [a for a in added if a] == MOD_TESTS


def check_red(run, test_id):
    """Step 7's check: a new_behavior test must fail properly; a guard test must pass.
    Only test files may change."""
    test = planned_test(run, test_id)
    name = f"07-red/{test_id}.json"
    changed = changed_files(run)
    not_tests = [f for f in changed if not is_test_file(run, f) and not only_declares_tests(run, f)]
    if not changed or not_tests:
        reason = ("nothing changed" if not changed
                  else f"the red step may only change test files, but changed {', '.join(not_tests)}")
        record(run, name, test_id, {}, {"ok": True}, False, "red", reason)
        raise StepError(reason)
    target = target_for(run, test["file"])
    baseline_ids = [t["id"] for t in run.read("03-baseline.json")["tests"]]

    ok, out = build(run)
    if not ok:
        info = classify_build_failure(run, out, test)
        accepted = test["kind"] == "new_behavior" and info["failure_kind"] == "missing_symbol"
        reason = ("fails to build only on the planned symbol in the new test; baseline tests in "
                  "this target are checked at green" if accepted else
                  f"build failed ({info['failure_kind']}) in {', '.join(info['error_files']) or 'unknown files'}"
                  + ("" if test["kind"] == "new_behavior" else "; a guard test must build and pass"))
        record(run, name, test_id, {}, info, accepted, "red", reason)
        if not accepted:
            raise StepError(reason)
        commit(run, f"test: {test_id} (red)")
        return

    result = run_tests(run)
    by_id = {t["id"]: t["outcome"] for t in result["tests"]}
    others_broken = [i for i in baseline_ids if i != target and by_id.get(i) != "passed"]
    target_passes = by_id.get(target) == "passed"
    if others_broken:
        accepted, outcome, reason = False, "red", f"breaks other tests: {', '.join(others_broken)}"
    elif test["kind"] == "guard":
        accepted, outcome = target_passes, "guard"
        reason = "passes, protecting existing behavior" if target_passes else "a guard test must pass"
    elif target_passes:
        accepted, outcome = True, "already_passing"
        reason = "already passes, so an earlier green step covered it; no green step needed"
    else:
        accepted, outcome, reason = red_failure(test, next(t for t in result["tests"] if t["id"] == target))
    record(run, name, test_id, result, {"ok": True}, accepted, outcome, reason)
    if not accepted:
        raise StepError(reason)
    commit(run, f"test: {test_id} ({outcome.replace('_', ' ')})")


def check_green(run, test_id):
    """Step 8's check: the test and the whole suite pass, and no test file changed."""
    target = target_for(run, planned_test(run, test_id)["file"])
    name = f"08-green/{test_id}.json"
    changed = changed_files(run)
    touched_tests = [f for f in changed if is_test_file(run, f)]
    if not changed or touched_tests:
        reason = ("nothing changed" if not changed
                  else f"the green step may not change tests, but changed {', '.join(touched_tests)}")
        record(run, name, test_id, {}, {"ok": True}, False, "green", reason)
        raise StepError(reason)
    ok, out = build(run)
    if not ok:
        files = error_files(run, compiler_errors(out))
        info = {"ok": False, "failure_kind": "other", "error_files": files, "output": trim(out)}
        in_tests = [f for f in files if is_test_file(run, f)]
        if in_tests:
            # In compiled languages the red check cannot see errors hidden behind the missing
            # symbol. Now the symbol exists, an error in a test file is the test's fault.
            reason = (f"the test does not compile now the symbol exists ({', '.join(in_tests)}); "
                      "back to the test writer, not counted against the implementer")
            record(run, name, test_id, {}, info, False, "back_to_red", reason)
            raise StepError(reason)
        record(run, name, test_id, {}, info, False, "green", "does not build")
        raise StepError("does not build:\n" + trim(out, 2000))
    result = run_tests(run)
    failing = [t["id"] for t in result["tests"] if t["outcome"] != "passed"]
    baseline_ids = {t["id"] for t in run.read("03-baseline.json")["tests"]}
    missing = sorted((baseline_ids | {target}) - {t["id"] for t in result["tests"]})
    accepted = result["exit_code"] == 0 and not failing and not missing
    reason = ("the test and the full suite pass" if accepted else
              f"failing: {', '.join(failing)}" if failing else
              f"tests disappeared: {', '.join(missing)}" if missing else
              f"test command exited with status {result['exit_code']}")
    record(run, name, test_id, result, {"ok": True}, accepted, "green", reason)
    if not accepted:
        raise StepError(reason)
    commit(run, f"feat: {test_id} (green)")

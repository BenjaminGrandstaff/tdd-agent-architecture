"""Steps 1-3: intake, repo map and baseline. No model involved."""
import hashlib
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from .core import StepError, sandbox, trim

BUILD_DIR = ".tdd-build"

JUNIT = f"{BUILD_DIR}/junit.xml"
PYTEST = (f"python -m pytest -q -p no:cacheprovider --continue-on-collection-errors --junitxml={JUNIT} "
          "-o junit_family=xunit1 -o junit_logging=all")
C_SOURCES = (".cpp", ".cc", ".c", ".h", ".hpp")


def is_python_script(root, path):
    if path.endswith(".py"):
        return True
    if "." in Path(path).name:
        return False
    try:
        with open(root / path, "rb") as f:
            first = f.readline(200)
    except (IsADirectoryError, FileNotFoundError):
        return False
    return first.startswith(b"#!") and b"python" in first


def is_rust_test_module(path):
    """Inline Rust test modules kept in their own files: src/**/tests.rs and src/**/tests/*.rs."""
    return path.endswith(".rs") and (Path(path).name == "tests.rs" or "/tests/" in path)


def detect(root, files):
    """The build system and test setup, from the files. None if there is no language we know."""
    if (root / "CMakeLists.txt").exists():
        return {"languages": ["C++"], "framework": "ctest",
                "commands": {
                    "build": f"cmake -S . -B {BUILD_DIR} -G Ninja >/dev/null && cmake --build {BUILD_DIR}",
                    "test": f"ctest --test-dir {BUILD_DIR} --output-on-failure",
                    "test_one": f"ctest --test-dir {BUILD_DIR} --output-on-failure -R '^{{id}}$'"},
                "sources": [f for f in files if f.endswith(C_SOURCES)]}
    if (root / "Cargo.toml").exists():
        lib = "--lib --tests" if (root / "src" / "lib.rs").exists() else "--tests"
        return {"languages": ["Rust"], "framework": "cargo", "test_dir": "tests",
                "commands": {"fetch": "cargo fetch --offline -q 2>/dev/null || cargo fetch -q",
                             "build": f"cargo test --offline --no-run {lib} 2>&1",
                             "test": f"cargo test --offline --no-fail-fast {lib} 2>&1",
                             "test_one": "cargo test --offline --test {stem} 2>&1"},
                "sources": [f for f in files if f.startswith("src/") and f.endswith(".rs")
                            and not is_rust_test_module(f)]}
    python = [f for f in files if is_python_script(root, f)]
    if python:
        tests = [f for f in python if Path(f).name.startswith("test_") or Path(f).stem.endswith("_test")]
        test_dir = str(Path(tests[0]).parent) if tests else None
        return {"languages": ["Python"], "framework": "pytest", "test_dir": test_dir,
                "commands": {"test": f"{PYTEST} {test_dir or 'tests'}", "test_one": f"{PYTEST} {{id}}"},
                "sources": [f for f in python if f not in tests and Path(f).name != "conftest.py"]}
    return None


CONFTEST = '''"""Test setup added by the TDD pipeline: imports the repo's Python scripts as modules,
including scripts without a .py extension."""
import importlib.machinery
import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[{depth}]


@pytest.fixture
def load_script():
    """load_script("name") imports the script at the repo root as a fresh module.
    Its __name__ is not "__main__", so its main block does not run."""
    def load(name):
        loader = importlib.machinery.SourceFileLoader(
            name.removesuffix(".py").replace("-", "_"), str(REPO / name))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        return module
    return load
'''


def bootstrap_pytest(run, root, files, scripts):
    """A repo with Python and no tests gets a minimal pytest setup, committed on its own:
    a conftest that can import the scripts, and one smoke test per script."""
    test_dir = "tests" if not (root / "tests").exists() else "tests/unit"
    if any(f.startswith(test_dir + "/") for f in files):
        raise StepError(f"{test_dir}/ already has files; a person needs to say where tests go", code=2)
    d = root / test_dir
    d.mkdir(parents=True)
    (d / "conftest.py").write_text(CONFTEST.replace("{depth}", str(len(Path(test_dir).parts))))
    smoke = ['"""Smoke tests added by the TDD pipeline: each script imports cleanly."""\n']
    for script in scripts:
        name = re.sub(r"\W", "_", script.removesuffix(".py"))
        smoke.append(f"\n\ndef test_{name}_loads(load_script):\n    assert load_script(\"{script}\")\n")
    (d / "test_setup.py").write_text("".join(smoke))
    run.git("add", "-A")
    run.git("commit", "-q", "-m", "test: add a pytest setup (bootstrap)")
    return [f"{test_dir}/conftest.py", f"{test_dir}/test_setup.py"], test_dir


CACHE = Path(os.environ.get("TDD_REPO_CACHE", Path.home() / ".cache" / "tdd-pipeline" / "repos"))


def mirror(url, commit):
    """A local mirror of the case's repo: cloned once, refreshed when the network allows,
    so runs work offline and give the same start every time."""
    path = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:12] + ".git")
    def has_commit():
        return subprocess.run(["git", "-C", str(path), "cat-file", "-e", f"{commit}^{{commit}}"],
                              capture_output=True).returncode == 0
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--mirror", url, str(path)], check=True)
    elif not has_commit():
        subprocess.run(["git", "-C", str(path), "fetch", "-q", "--prune"], check=False)
    if not has_commit():
        raise StepError(f"commit {commit} is not in {url}, or the repo cannot be reached")
    return path


def intake(run, case_dir):
    """Step 1: the CR and a working copy at the case's commit."""
    case_dir = Path(case_dir).resolve()
    case = json.loads((case_dir / "case.json").read_text())
    body = (case_dir / "cr.md").read_text()
    title = body.splitlines()[0].lstrip("# ").strip()
    if not run.work.exists():
        subprocess.run(["git", "clone", "-q", str(mirror(case["repo"], case["commit"])),
                        str(run.work)], check=True)
    run.git("checkout", "-q", "-B", f"tdd/{case['id']}", case["commit"])
    run.git("config", "user.name", "tdd-pipeline")
    run.git("config", "user.email", "tdd-pipeline@localhost")
    if case.get("setup_patch") and not run.git("log", "-1", "--format=%s").startswith("case setup"):
        # Evaluation only: puts the repo in the state the case needs (such as failing tests)
        subprocess.run(["git", "-C", str(run.work), "apply", str(case_dir / case["setup_patch"])], check=True)
        run.git("commit", "-qam", f"case setup: {case['setup_patch']}")
    with open(run.work / ".git" / "info" / "exclude", "a") as f:
        f.write(f"\n{BUILD_DIR}/\n__pycache__/\n.pytest_cache/\n")
    run.write("00-run.json", {"case_dir": str(case_dir), "subdir": case.get("subdir", ""),
                              "image": case["image"]})
    cr = {"id": case["id"], "title": title, "body": body, "links": [],
          "repo": {"url": case["repo"], "commit": case["commit"]}, "source": "file"}
    run.write("01-cr.json", cr, "cr")
    return cr


def cmake_test_targets(root):
    """CTest targets and their source files, from add_executable and add_test."""
    targets = []
    for cml in sorted(root.rglob("CMakeLists.txt")):
        if BUILD_DIR in cml.parts:
            continue
        text = re.sub(r"#.*", "", cml.read_text())
        exes = {m[0]: m[1].split() for m in re.findall(r"add_executable\(\s*(\S+)\s+([^)]*)\)", text)}
        base = cml.parent.relative_to(root)
        for name, command in re.findall(r"add_test\(\s*NAME\s+([^\s)]+)\s+COMMAND\s+([^\s)]+)", text):
            files = [str(base / f) for f in exes.get(command, []) if not f.startswith("$")]
            targets.append({"id": name, "files": [f.removeprefix("./") for f in files]})
    return targets


def symbols(root, files):
    kinds = {"function": "function", "prototype": "function", "method": "method", "member": "method",
             "class": "type", "struct": "type", "typedef": "type", "namespace": "module",
             "variable": "constant", "constant": "constant", "enum": "type", "trait": "type",
             "enumerator": "constant", "macro": "function"}
    result = []
    for group, extra in ((([f for f in files if "." in Path(f).name]), []),
                         (([f for f in files if "." not in Path(f).name]), ["--language-force=Python"])):
        if not group:
            continue
        out = subprocess.run(["ctags", "--output-format=json", "--fields=+nSZ", "--kinds-C++=+p",
                              *extra, "-f", "-", *group], cwd=root, capture_output=True, text=True).stdout
        for line in out.splitlines():
            tag = json.loads(line)
            if tag.get("kind") not in kinds or tag["name"].startswith("__anon"):
                continue
            if tag["kind"] == "variable" and (tag.get("scope") or not tag["name"].isupper()):
                continue                       # module-level CONSTANTS only
            result.append({"name": tag["name"], "kind": kinds[tag["kind"]],
                           "signature": (tag.get("typeref", "").removeprefix("typename:") + " "
                                         + tag["name"] + tag.get("signature", "")).strip(),
                           "file": tag["path"], "line": tag["line"]})
    return sorted(result, key=lambda s: (s["file"], s["line"], s["name"]))


def test_stem(path):
    stem = Path(path).stem
    return stem.removeprefix("test_").removesuffix("_test")


def covers(source, test_file):
    """Naming rule: test_jenkins_job.py and greeting_test.cpp cover jenkins-job and greeting.cpp."""
    return Path(source).name.split(".")[0].replace("-", "_") == test_stem(test_file)


def repo_map(run):
    """Step 2: commands, files, symbols and which tests cover which files. A Python repo
    with no tests first gets a minimal pytest setup."""
    settings = run.read("00-run.json")
    root = run.work / settings["subdir"]

    def tracked():
        return sorted(subprocess.run(["git", "ls-files"], cwd=root, capture_output=True,
                                     text=True, check=True).stdout.split())
    files = tracked()
    system = detect(root, files)
    if system is None:
        raise StepError("no supported language or build system found, so no test command; "
                        "a person needs to give one", code=2)
    bootstrap = []
    if system["framework"] == "pytest" and system["test_dir"] is None:
        bootstrap, test_dir = bootstrap_pytest(run, root, files, system["sources"])
        files = tracked()
        system = detect(root, files)
    if system["framework"] == "cargo":
        # Dependencies are fetched once, with network; builds and tests then run offline
        code, out = sandbox(run, system["commands"]["fetch"], settings["image"], network=True)
        if code != 0:
            raise StepError("cargo fetch failed:\n" + trim(out))
        inline = [f for f in files if f.startswith("src/") and is_rust_test_module(f)]
        targets = ([{"id": "lib", "files": inline}] if (root / "src" / "lib.rs").exists() else []) + \
                  [{"id": f, "files": [f]} for f in files if f.startswith("tests/") and f.endswith(".rs")]
    elif system["framework"] == "ctest":
        targets = cmake_test_targets(root)
    else:
        targets = [{"id": f, "files": [f]} for f in files
                   if f.startswith(system["test_dir"] + "/") and Path(f).name.startswith("test_")]
    test_map = []
    for src in system["sources"]:
        covering = sorted(t["id"] for t in targets if any(covers(src, f) for f in t["files"]))
        if covering:
            test_map.append({"source": src, "tests": covering, "from": "naming"})
    import_name = None
    if system["framework"] == "cargo":
        import tomllib
        cargo = tomllib.loads((root / "Cargo.toml").read_text())
        import_name = (cargo.get("lib", {}).get("name") or cargo["package"]["name"]).replace("-", "_")
    repo = {"subdir": settings["subdir"], "languages": system["languages"], "import_name": import_name,
            "framework": system["framework"], "commands": system["commands"],
            "test_dir": system.get("test_dir"), "bootstrap": bootstrap, "files": files,
            "source_files": system["sources"], "symbols": symbols(root, system["sources"]),
            "test_map": test_map, "test_targets": targets}
    run.write("02-repo-map.json", repo, "repo-map")
    return repo


CTEST_LINE = re.compile(r"^\s*\d+/\d+ Test\s+#\d+: (\S+) \.*\s*(\*\*\*)?(\w[\w ]*?)\s+[\d.]+ sec", re.M)


def parse_ctest(output):
    tests = []
    for name, _, status in CTEST_LINE.findall(output):
        outcome = "passed" if status == "Passed" else "failed"
        tests.append({"id": name, "outcome": outcome})
    return tests


def parse_junit(path, root):
    """pytest's JUnit report, as one result per test file (the unit the checks work in)."""
    if not path.exists():
        return []
    by_file = {}
    for case in ET.parse(path).getroot().iter("testcase"):
        file = case.get("file") or (case.get("classname") or case.get("name", "")).replace(".", "/") + ".py"
        entry = by_file.setdefault(file, {"id": file, "outcome": "passed", "cases": {}})
        problem = case.find("failure")
        if problem is None:
            problem = case.find("error")
        name = case.get("name", "").split("[")[0]
        if name and entry["cases"].get(name) != "failed":
            entry["cases"][name] = "passed" if problem is None else "failed"
        if problem is None or entry["outcome"] != "passed":
            continue
        text = " ".join(filter(None, [problem.get("message", ""), problem.text or "",
                                       *(e.text or "" for e in case.iter("system-err"))]))
        if problem.tag == "error" and "collection" not in problem.get("message", ""):
            kind = "fixture"
        elif re.search(r"\b(SyntaxError|IndentationError)\b", text):
            kind = "syntax"
        elif re.search(r"\b(ImportError|ModuleNotFoundError)\b", text):
            kind = "import"
        elif problem.tag == "error":
            kind = "other"
        elif re.search(r"\bAssertionError\b|^assert ", text, re.M):
            kind = "assertion"
        else:
            kind = "other"
        entry.update(outcome="error" if problem.tag == "error" else "failed",
                     failure_kind=kind, output=trim(text, 1500))
    return sorted(by_file.values(), key=lambda t: t["id"])


CARGO_RUNNING = re.compile(r"^\s+Running (?:unittests )?(\S+) \(", re.M)
CARGO_TEST = re.compile(r"^test (\S+) \.\.\. (ok|FAILED|ignored)", re.M)


def parse_cargo(output):
    """cargo test output, as one result per test target: lib, or tests/<name>.rs."""
    results = []
    parts = CARGO_RUNNING.split(output)
    for path, body in zip(parts[1::2], parts[2::2]):
        target = "lib" if path.startswith("src/") else path
        found = CARGO_TEST.findall(body)
        failed = [name for name, status in found if status == "FAILED"]
        entry = {"id": target, "outcome": "failed" if failed else "passed",
                 "cases": {name.split("::")[-1]: "failed" if status == "FAILED" else "passed"
                           for name, status in found if status != "ignored"}}
        if failed:
            detail = body[body.find("---- "):] if "---- " in body else body
            entry.update(failure_kind="assertion" if re.search(r"assert|left == right|left != right", detail)
                         else "other", output=trim(detail, 1500))
        results.append(entry)
    return results


def build(run):
    """Build in the sandbox. Returns (ok, output). Languages with no build step always pass."""
    repo, image = run.read("02-repo-map.json"), run.read("00-run.json")["image"]
    if not repo["commands"].get("build"):
        return True, ""
    code, out = sandbox(run, repo["commands"]["build"], image)
    return code == 0, out


def run_tests(run, target=None):
    repo, image = run.read("02-repo-map.json"), run.read("00-run.json")["image"]
    command = (repo["commands"]["test_one"].replace("{id}", target).replace("{stem}", Path(target).stem)
               if target else repo["commands"]["test"])
    root = run.work / repo["subdir"]
    (root / JUNIT).unlink(missing_ok=True)
    code, out = sandbox(run, command, image)
    parse = {"pytest": lambda: parse_junit(root / JUNIT, root), "cargo": lambda: parse_cargo(out)}
    tests = parse.get(repo["framework"], lambda: parse_ctest(out))()
    return {"command": command, "exit_code": code, "tests": tests, "output": out}


def baseline(run):
    """Step 3: everything must build and pass before any change."""
    ok, out = build(run)
    if not ok:
        raise StepError("the project does not build at the CR's commit:\n" + trim(out))
    result = run_tests(run)
    failed = [t["id"] for t in result["tests"] if t["outcome"] != "passed"]
    record = {"command": result["command"], "exit_code": result["exit_code"],
              "tests": result["tests"], "build": {"ok": True},
                  "verdict": {"accepted": result["exit_code"] == 0 and not failed and bool(result["tests"]), "outcome": "baseline",
                          "reason": (f"failing before any change: {', '.join(failed)}" if failed
                                     else "no tests found" if not result["tests"]
                                         else f"test command exited with status {result['exit_code']}" if result["exit_code"]
                                         else f"{len(result['tests'])} tests pass")}}
    run.write("03-baseline.json", record, "test-run")
    if not record["verdict"]["accepted"]:
        raise StepError(record["verdict"]["reason"], code=2)
    return record

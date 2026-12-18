"""Steps 1-3: intake, repo map and baseline. No model involved."""
import json
import re
import subprocess
from pathlib import Path

from .core import StepError, sandbox, trim

BUILD_DIR = ".tdd-build"

# Build systems, in order of preference. {id} in test_one is a test target's id.
BUILD_SYSTEMS = [
    {"marker": "CMakeLists.txt", "languages": ["C++"], "image": "tdd-cpp",
     "commands": {
         "build": f"cmake -S . -B {BUILD_DIR} -G Ninja >/dev/null && cmake --build {BUILD_DIR}",
         "test": f"ctest --test-dir {BUILD_DIR} --output-on-failure",
         "test_one": f"ctest --test-dir {BUILD_DIR} --output-on-failure -R '^{{id}}$'"}},
]


def intake(run, case_dir):
    """Step 1: the CR and a working copy at the case's commit."""
    case_dir = Path(case_dir).resolve()
    case = json.loads((case_dir / "case.json").read_text())
    body = (case_dir / "cr.md").read_text()
    title = body.splitlines()[0].lstrip("# ").strip()
    if not run.work.exists():
        subprocess.run(["git", "clone", "-q", case["repo"], str(run.work)], check=True)
    run.git("checkout", "-q", "-B", f"tdd/{case['id']}", case["commit"])
    run.git("config", "user.name", "tdd-pipeline")
    run.git("config", "user.email", "tdd-pipeline@localhost")
    with open(run.work / ".git" / "info" / "exclude", "a") as f:
        f.write(f"\n{BUILD_DIR}/\n")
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
    out = subprocess.run(["ctags", "--output-format=json", "--fields=+nS", "--kinds-C++=+p",
                          "-f", "-", *files], cwd=root, capture_output=True, text=True).stdout
    kinds = {"function": "function", "prototype": "function", "method": "method",
             "class": "type", "struct": "type", "typedef": "type", "namespace": "module"}
    result = []
    for line in out.splitlines():
        tag = json.loads(line)
        if tag.get("kind") not in kinds or tag["name"].startswith("__anon"):
            continue
        result.append({"name": tag["name"], "kind": kinds[tag["kind"]],
                       "signature": (tag.get("typeref", "").removeprefix("typename:") + " "
                                     + tag["name"] + tag.get("signature", "")).strip(),
                       "file": tag["path"], "line": tag["line"]})
    return sorted(result, key=lambda s: (s["file"], s["line"], s["name"]))


def repo_map(run):
    """Step 2: commands, files, symbols and which tests cover which files."""
    settings = run.read("00-run.json")
    root = run.work / settings["subdir"]
    system = next((b for b in BUILD_SYSTEMS if (root / b["marker"]).exists()), None)
    if system is None:
        raise StepError("no supported build system found, so no test command; "
                        "a person needs to give one", code=2)
    files = sorted(subprocess.run(["git", "ls-files"], cwd=root, capture_output=True,
                                  text=True, check=True).stdout.split())
    targets = cmake_test_targets(root)
    test_files = {f for t in targets for f in t["files"]}
    source_files = [f for f in files if f.endswith((".cpp", ".cc", ".c", ".h", ".hpp"))]
    test_map = []
    for src in source_files:
        if src in test_files:
            continue
        stem = Path(src).stem
        covering = sorted(t["id"] for t in targets
                          if any(Path(f).stem in (f"{stem}_test", f"test_{stem}") for f in t["files"]))
        if covering:
            test_map.append({"source": src, "tests": covering, "from": "naming"})
    repo = {"subdir": settings["subdir"], "languages": system["languages"],
            "commands": system["commands"], "files": files,
            "symbols": symbols(root, source_files), "test_map": test_map,
            "test_targets": targets}
    run.write("02-repo-map.json", repo, "repo-map")
    return repo


CTEST_LINE = re.compile(r"^\s*\d+/\d+ Test\s+#\d+: (\S+) \.*\s*(\*\*\*)?(\w[\w ]*?)\s+[\d.]+ sec", re.M)


def parse_ctest(output):
    tests = []
    for name, _, status in CTEST_LINE.findall(output):
        outcome = "passed" if status == "Passed" else "failed"
        tests.append({"id": name, "outcome": outcome})
    return tests


def build(run):
    """Build in the sandbox. Returns (ok, output)."""
    repo, image = run.read("02-repo-map.json"), run.read("00-run.json")["image"]
    code, out = sandbox(run, repo["commands"]["build"], image)
    return code == 0, out


def run_tests(run, target=None):
    repo, image = run.read("02-repo-map.json"), run.read("00-run.json")["image"]
    command = (repo["commands"]["test_one"].replace("{id}", target) if target
               else repo["commands"]["test"])
    code, out = sandbox(run, command, image)
    return {"command": command, "exit_code": code, "tests": parse_ctest(out), "output": out}


def baseline(run):
    """Step 3: everything must build and pass before any change."""
    ok, out = build(run)
    if not ok:
        raise StepError("the project does not build at the CR's commit:\n" + trim(out))
    result = run_tests(run)
    failed = [t["id"] for t in result["tests"] if t["outcome"] != "passed"]
    record = {"command": result["command"], "exit_code": result["exit_code"],
              "tests": result["tests"], "build": {"ok": True},
              "verdict": {"accepted": not failed and bool(result["tests"]), "outcome": "baseline",
                          "reason": (f"failing before any change: {', '.join(failed)}" if failed
                                     else "no tests found" if not result["tests"]
                                     else f"{len(result['tests'])} tests pass")}}
    run.write("03-baseline.json", record, "test-run")
    if not record["verdict"]["accepted"]:
        raise StepError(record["verdict"]["reason"], code=2)
    return record

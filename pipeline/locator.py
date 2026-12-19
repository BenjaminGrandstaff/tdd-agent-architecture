"""Step 5: the locator. Code searches the source for the names in the CR and criteria and
ranks the files; the locator agent picks which files and symbols each criterion changes.
Code checks the result. Later steps edit only the files it names."""
import json
import re
import subprocess
from pathlib import PurePosixPath

from . import checks, llm
from .core import SCHEMAS, StepError, check

MAX_ATTEMPTS = 3
MAX_FILES = 12            # candidate files shown to the agent
MAX_LINES = 60            # matching lines (with context) shown per file
LARGE_FILE = 300          # files longer than this reach the implementer as excerpts

LOCATOR = """You are the locator in a test-driven development pipeline.
Given a change request, its acceptance criteria, and the places in the source where the
names it mentions appear, decide which files and symbols must change for each criterion.
Later steps may edit only the files you name, so include every file the change needs:
- code that must change, and code that must change because of it, such as every
  exhaustive match over an enum that gains a variant, or a version constant a convention
  says to bump;
- non-code files the CR asks to change, such as settings or documentation.
Choose the smallest set that meets the criteria. Never name test files: tests are planned
separately. For each change give the criterion, the file, the symbol (a function, type,
constant or variant, by bare name), whether it is changed or added, a test file that
should cover it (an existing test file, or a new one in the test folder), and why.
Cover every criterion, including compatibility guards: for those, point to the existing
behavior the test protects, even if the same file is already listed for another criterion."""


def terms(text):
    """Names worth searching for: `code spans`, CamelCase, snake_case and CONSTANT words."""
    found = set(re.findall(r"`([^`\s]+)`", text))
    found |= set(re.findall(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+\b", text))
    found |= set(re.findall(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", text))
    found |= set(re.findall(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b", text))
    cleaned = {t.strip("().,;:\"'").split("::")[-1].split(".")[-1] for t in found}
    return sorted(t for t in cleaned if len(t) > 2 and re.fullmatch(r"[\w-]+", t))


def candidates(run):
    """Source files ranked by how many of the CR's names they contain, with matching lines."""
    repo = run.read("02-repo-map.json")
    root = run.work / repo["subdir"]
    text = run.read("01-cr.json")["body"] + json.dumps(run.read("04-criteria.json"))
    names = terms(text)
    sources = [f for f in repo["files"] if not checks.is_test_file(run, f)]
    # Two-word phrases in the prose, as code might spell them ("schema version" finds
    # CURRENT_SCHEMA_VERSION): searched as case-insensitive substrings
    words = re.findall(r"\b[a-z]{3,}\b", run.read("01-cr.json")["body"].lower())
    phrases = sorted({f"{a}_{b}" for a, b in zip(words, words[1:]) if a != b})
    hits = {}
    searches = [(n, ["-w", "-F"]) for n in names] + [(p, ["-i", "-F"]) for p in phrases]
    for name, how in searches:
        out = subprocess.run(["git", "grep", "-n", "-I", *how, name, "--", *sources],
                             cwd=root, capture_output=True, text=True).stdout
        for line in out.splitlines():
            path, num, _ = line.split(":", 2)
            hits.setdefault(path, {}).setdefault(name, set()).add(int(num))
    ranked = sorted(hits, key=lambda f: (-len(hits[f]), -sum(len(v) for v in hits[f].values()), f))
    found = sorted({n for f in hits for n in hits[f]})
    return found, [(f, hits[f]) for f in ranked[:MAX_FILES]], len(hits)


def excerpt(root, path, lines, context=2, limit=MAX_LINES):
    text = (root / path).read_text().splitlines()
    keep = sorted({n for line in lines for n in range(max(1, line - context), min(len(text), line + context) + 1)})
    out, last = [], 0
    for n in keep[:limit]:
        if n != last + 1:
            out.append("   ...")
        out.append(f"{n:5}: {text[n - 1]}")
        last = n
    if len(keep) > limit:
        out.append(f"   ... ({len(keep) - limit} more lines with matches)")
    return "\n".join(out)


def packet(run):
    repo = run.read("02-repo-map.json")
    root = run.work / repo["subdir"]
    names, ranked, total = candidates(run)
    blocks = []
    for path, found in ranked:
        lines = sorted(n for v in found.values() for n in v)
        blocks.append(f"--- {path} (mentions {', '.join(sorted(found))}) ---\n{excerpt(root, path, lines)}\n")
    sources = [f for f in repo["files"] if not checks.is_test_file(run, f)]
    return "\n".join([
        f"Change request\n{run.read('01-cr.json')['body']}",
        f"Acceptance criteria\n{json.dumps(run.read('04-criteria.json')['criteria'], indent=2)}",
        f"Language: {', '.join(repo['languages'])}. New test files go in {repo.get('test_dir') or 'the existing test files'}.",
        "Files that are not tests\n" + "\n".join(sources[:400]),
        f"Where the names {', '.join(names)} appear: the {len(ranked)} files with the most "
        f"matches, of {total}\n" + "\n".join(blocks),
    ])


def schema():
    s = json.loads((SCHEMAS / "change-surface.schema.json").read_text())
    for key in ("$schema", "$id", "title", "description"):
        s.pop(key, None)
    return s


def check_surface(run, surface):
    check(surface, "change-surface")
    repo = run.read("02-repo-map.json")
    root = run.work / repo["subdir"]
    criteria = {c["id"] for c in run.read("04-criteria.json")["criteria"]}
    problems = []
    for c in surface["changes"]:
        where = f"{c['criterion']} {c['file']}"
        path = PurePosixPath(c["file"])
        full = root / path
        if c["criterion"] not in criteria:
            problems.append(f"{where}: no such criterion")
        if (path == PurePosixPath(".") or path.as_posix() != c["file"] or ".." in path.parts
                or not full.resolve().is_relative_to(root.resolve()) or full.is_symlink()):
            problems.append(f"{where}: the file must be inside the project folder")
        elif checks.is_test_file(run, c["file"]):
            problems.append(f"{where}: is a test file; name only files the change itself edits")
        elif full.is_dir():
            problems.append(f"{where}: is a directory; name a file")
        elif c["action"] == "change" and not full.is_file():
            problems.append(f"{where}: does not exist (use action add for a new file)")
    missing = sorted(criteria - {c["criterion"] for c in surface["changes"]})
    if missing:
        problems.append(f"no change named for criteria {', '.join(missing)}; every criterion needs one, "
                        "even if it is only the file whose behavior the test checks")
    return problems


def locate(run):
    """Step 5 with the locator agent: writes 05-change-surface.json."""
    base = packet(run)
    retry = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        surface = llm.call(run, "locator", LOCATOR, "Give the change surface." + retry, schema(),
                           f"attempt {attempt}", shared=base, attempt=attempt)
        try:
            problems = check_surface(run, surface)
        except StepError as e:
            problems = [str(e)]
        if not problems:
            run.write("05-change-surface.json", surface, "change-surface")
            files = sorted({c["file"] for c in surface["changes"]})
            print(f"  locate {len(files)} files (attempt {attempt}): {', '.join(files)}")
            return surface
        print(f"  locate attempt {attempt} rejected: {'; '.join(problems)}")
        retry = ("\n\nYour previous answer was rejected:\n- " + "\n- ".join(problems)
                 + f"\nYour previous answer:\n{json.dumps(surface, indent=2)}\n")
    raise StepError(f"no acceptable change surface after {MAX_ATTEMPTS} attempts")


def surface_files(run):
    if not run.file("05-change-surface.json").exists():
        return []
    return sorted({c["file"] for c in run.read("05-change-surface.json")["changes"]})


def surface_symbols(run, path):
    if not run.file("05-change-surface.json").exists():
        return []
    return sorted({c["symbol"] for c in run.read("05-change-surface.json")["changes"] if c["file"] == path})

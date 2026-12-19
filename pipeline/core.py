"""Shared pieces: the run folder, schema checks, and running commands in the sandbox."""
import json
import os
import subprocess
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / "schemas"
OUTPUT_LIMIT = 6000          # characters of tool output kept, start and end


class StepError(Exception):
    """A step failed (exit 1) or stopped for a person (exit 2), with a reason."""
    def __init__(self, reason, code=1):
        super().__init__(reason)
        self.code = code


class Run:
    """A run folder: step files, the working copy in work/, and usage.jsonl."""
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.work = self.path / "work"

    def file(self, name):
        return self.path / name

    def read(self, name):
        path = self.file(name)
        if not path.exists():
            raise StepError(f"{name} is missing; run the step that writes it first")
        return json.loads(path.read_text())

    def write(self, name, data, schema=None):
        if schema:
            check(data, schema)
        path = self.file(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n")
        return path

    def git(self, *args, check=True):
        return subprocess.run(["git", "-C", str(self.work), *args], check=check,
                              capture_output=True, text=True).stdout


def check(data, schema_name):
    schema = json.loads((SCHEMAS / f"{schema_name}.schema.json").read_text())
    errors = list(Draft202012Validator(schema).iter_errors(data))
    if errors:
        e = errors[0]
        raise StepError(f"output does not match {schema_name}: "
                        f"{'/'.join(map(str, e.path))}: {e.message}")


def trim(text, limit=OUTPUT_LIMIT):
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n[... {len(text) - limit} characters cut ...]\n{text[-half:]}"


CACHE_ROOT = Path(os.environ.get("TDD_CACHE", Path.home() / ".cache" / "tdd-pipeline"))


def image_mounts(run, image):
    """Caches an image needs: Rust gets the shared crate cache and a build folder per run."""
    if image == "tdd-rust":
        (CACHE_ROOT / "cargo").mkdir(parents=True, exist_ok=True)
        (run.path / "target").mkdir(exist_ok=True)
        return ["-v", f"{CACHE_ROOT / 'cargo'}:/cargo:z", "-v", f"{run.path / 'target'}:/work-target:Z"]
    return []


def sandbox(run, command, image, timeout=900, network=False):
    """Run a shell command in a throwaway container, with no network unless asked, in the
    repo's subfolder. Returns (exit code, combined output)."""
    settings = run.read("00-run.json")
    mounts = ["-v", f"{run.work}:/work:Z", *image_mounts(run, image)]
    if settings.get("case_dir"):
        mounts += ["-v", f"{settings['case_dir']}:/case:ro,z"]
    rel = settings.get("subdir", "")
    try:
        p = subprocess.run(["podman", "run", "--rm", *([] if network else ["--network", "none"]), *mounts,
                            "-w", f"/work/{rel}".rstrip("/"), image, "sh", "-c", command],
                           capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:
        return 124, f"timed out after {timeout}s\n{e.stdout or ''}"

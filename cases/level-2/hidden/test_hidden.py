"""Hidden acceptance tests for level 2. Never shown to the pipeline.
Runs a copy of the script in a temporary folder, so it reads the test's own jobs/."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(os.environ["SCRIPT"])


def run(root, *args):
    shutil.copy(SCRIPT, root / "jenkins-job")
    return subprocess.run([sys.executable, str(root / "jenkins-job"), *args],
                          capture_output=True, text=True)


def job(root, name, template, repo):
    (root / "jobs").mkdir(exist_ok=True)
    (root / "jobs" / f"{name}.toml").write_text(f'template = "{template}"\nrepo = "{repo}"\n')


def test_lists_jobs_sorted_with_template_and_repo(tmp_path):
    job(tmp_path, "zeta", "python", "https://example.com/zeta.git")
    job(tmp_path, "alpha", "rust", "git@example.com:me/alpha.git")
    job(tmp_path, "mid-job", "cpp-cmake", "https://example.com/mid.git")
    p = run(tmp_path, "list")
    assert p.returncode == 0, p.stderr
    assert [line.split() for line in p.stdout.splitlines()] == [
        ["alpha", "rust", "git@example.com:me/alpha.git"],
        ["mid-job", "cpp-cmake", "https://example.com/mid.git"],
        ["zeta", "python", "https://example.com/zeta.git"],
    ]


def test_columns_line_up(tmp_path):
    job(tmp_path, "a", "rust", "https://example.com/a.git")
    job(tmp_path, "a-much-longer-name", "cpp-cmake", "https://example.com/b.git")
    job(tmp_path, "an-even-longer-name-of-30-char", "python", "https://example.com/c.git")
    lines = run(tmp_path, "list").stdout.splitlines()
    starts = {line.index("https://") for line in lines}
    assert len(starts) == 1, lines


def test_no_jobs_prints_nothing(tmp_path):
    (tmp_path / "jobs").mkdir()
    p = run(tmp_path, "list")
    assert (p.returncode, p.stdout) == (0, "")


def test_templates_command_still_works(tmp_path):
    shutil.copytree(SCRIPT.parent / "templates", tmp_path / "templates")
    p = run(tmp_path, "templates")
    assert p.returncode == 0 and "python" in p.stdout

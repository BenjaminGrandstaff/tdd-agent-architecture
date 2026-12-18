"""Stands in for the agents during testing: copies hand-written step files and applies
hand-written edits from a case's replay folder, so the code steps can be tested with no model."""
import json
import subprocess

from .core import StepError


def copy_step(run, replay_dir, name, schema):
    data = (replay_dir / name).read_text()
    run.write(name, json.loads(data), schema)


def apply_edit(run, patch):
    if not patch.exists():
        raise StepError(f"no replay edit {patch.name}")
    subprocess.run(["git", "-C", str(run.work), "apply", "--whitespace=nowarn", str(patch.resolve())],
                   check=True, capture_output=True, text=True)

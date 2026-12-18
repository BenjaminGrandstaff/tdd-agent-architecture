"""Step 4: the analyst agent. Turns the CR into acceptance criteria, and stops the run for a
person when the CR is unclear or too broad. Gets a summary of the repo, not its code."""
import json

from . import llm
from .core import SCHEMAS, StepError, check

ANALYST = """You are the analyst in a test-driven development pipeline.
You read a change request (CR) and turn it into acceptance criteria that automated tests
can check. Later steps plan tests from your criteria and write code until they pass.

- Each criterion is given / when / then, concrete enough that a test can check it: name
  the command, function, setting or file, and the exact expected result where the CR
  gives it. Do not invent requirements the CR does not state.
- Record as an assumption anything you must decide that a reasonable developer would
  decide the same way without asking.
- Record an open question only when the CR leaves a decision that changes what to build
  and no reasonable default exists: for example no measurable goal ("make it faster",
  "improve it"), or two readings that lead to different code. An open question stops the
  run until a person answers it, so do not ask what you can reasonably assume.
- Set too_broad when the CR needs several independent changes that should each be their
  own run, and list them in split_suggestion.
- If you have open questions or the CR is too broad, still give whatever criteria are
  clear, or none."""


def schema():
    s = json.loads((SCHEMAS / "criteria.schema.json").read_text())
    for key in ("$schema", "$id", "title", "description"):
        s.pop(key, None)
    s["required"] = sorted(set(s["required"]) | {"split_suggestion"})
    return s


def packet(run):
    repo = run.read("02-repo-map.json")
    cr = run.read("01-cr.json")
    tests = sorted({f for t in repo["test_targets"] for f in t["files"]})
    names = sorted({f"{s['file']}: {s['name']}" for s in repo["symbols"]})
    return "\n".join([
        f"Change request\n{cr['body']}",
        f"Language: {', '.join(repo['languages'])}. Test framework: {repo['framework']}.",
        "Files in the repo\n" + "\n".join(repo["files"][:300]),
        "Test files\n" + ("\n".join(tests) or "(none)"),
        "Names defined in the source\n" + "\n".join(names[:400]),
    ])


def analyze(run):
    """Step 4. Writes 04-criteria.json; stops (exit 2) on open questions or a too-broad CR."""
    criteria = llm.call(run, "analyst", ANALYST, packet(run), schema())
    check(criteria, "criteria")
    run.write("04-criteria.json", criteria, "criteria")
    print(f"  criteria {len(criteria['criteria'])}: " + "; ".join(
        f"{c['id']} {c['then'][:60]}" for c in criteria["criteria"]))
    if criteria["too_broad"]:
        raise StepError("the CR is too broad for one run; split it: "
                        + "; ".join(criteria.get("split_suggestion", [])), code=2)
    if criteria["open_questions"]:
        raise StepError("the CR needs answers first: " + " | ".join(criteria["open_questions"]), code=2)
    if not criteria["criteria"]:
        raise StepError("no acceptance criteria could be drawn from the CR", code=2)
    return criteria

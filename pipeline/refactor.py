"""Step 9: refactor (optional). With every test passing, the refactorer tidies the code
the run changed; code keeps its edits only if the build and the whole suite still pass.
A refactor that cannot be made to pass is dropped, not fatal: the untidied change stands."""
from . import agents, checks, llm, review
from .core import trim

CONTEXT = 30        # lines of context around each changed part in the packet

REFACTORER = """You tidy code that was just changed test-first; every test passes now.
You get the change request, and the diff of the source files the change touched, with
surrounding lines. Improve only the lines the change added or modified:
- remove duplication the change itself added (copied logic, overloads that repeat a body);
  duplication that was there before the change is not yours to remove;
- give new names that say what things are;
- simplify new structure (needless branches, variables or helpers).
Keep the refactor local: do not change any item's visibility, move code between files or
modules, or make one module call into another that it did not call before.
Never change behavior: same results, errors, output and public signatures as callers use
them. Do not touch tests, do not reformat untouched code, and do not add features,
comments about the change, or error handling that was not there.
If the change is already clean, reply with no edits: that is a good answer.

Reply with edits: path (as in the diff, relative to the project), the exact old text
(it must occur exactly once in the file), and the new text. Reply with the JSON only."""


def files(run):
    return [f for f in review.source_files(run) if not checks.only_declares_tests(run, f)]


def packet(run, paths, retry):
    cr = run.read("01-cr.json")
    pre = review.prefix(run)
    diff = run.git("diff", f"-U{CONTEXT}", review.base_commit(run), "HEAD", "--", *[pre + f for f in paths])
    if pre:
        diff = diff.replace(f"a/{pre}", "a/").replace(f"b/{pre}", "b/")
    return (f"Change request: {cr['title']}\n{cr['body']}\n\n"
            f"Files you may edit: {', '.join(paths)}\n\n"
            f"The change, as a diff of those files\n{trim(diff, 60000)}\n"
            + (f"\n{retry}" if retry else ""))


def refactor(run, reply=None):
    """Writes 09-refactor.json. reply stands in for the agent (replay and tests)."""
    paths = files(run)
    record = {"files": paths, "attempts": [], "outcome": "nothing_to_tidy"}
    if not paths:
        run.write("09-refactor.json", record)
        return record
    retry = ""
    for attempt in range(1, agents.MAX_ATTEMPTS + 1):
        answer = reply if reply is not None else llm.call(
            run, "refactorer", REFACTORER, packet(run, paths, retry), agents.EDITS_SCHEMA, f"attempt {attempt}",
            attempt=attempt)
        if not answer["edits"]:
            record["attempts"].append({"edits": 0, "accepted": True, "reason": answer.get("note", "")})
            break
        reason = None
        try:
            agents.apply_edits(run, answer["edits"], set(paths))
        except agents.EditError as e:
            reason = str(e)
        if reason is None and not run.git("status", "--porcelain").strip():
            record["attempts"].append({"edits": len(answer["edits"]), "accepted": True,
                                       "reason": "the edits changed nothing"})
            break
        if reason is None and not review.suite_passes(run):
            reason = "after your edits the build or a test fails, so they change behavior or break the code"
        record["attempts"].append({"edits": len(answer["edits"]), "accepted": reason is None,
                                   "reason": reason or answer.get("note", "")})
        if reason is None:
            checks.commit(run, "refactor: tidy the change")
            record["outcome"] = "refactored"
            record["diff"] = trim(run.git("show", "--format=", "HEAD"), 6000)
            break
        agents.reset(run)
        print(f"  refactor attempt {attempt} rejected: {reason[:200]}")
        if reply is not None:
            record["outcome"] = "dropped"
            break
        retry = f"Your last edits were undone: {reason}. Try smaller edits, or reply with none."
    else:
        record["outcome"] = "dropped"
    run.write("09-refactor.json", record)
    print(f"  refactor {record['outcome'].replace('_', ' ')}")
    return record

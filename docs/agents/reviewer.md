# Reviewer

**Step:** 10. Review — see [pipeline](../pipeline.md)

**Job:** Checks the change does what the CR asked, no more and no less.

## Before the agent: code checks

- The full suite passes.
- No green (implementer) commit changed a test file.
- No source file changed outside the change surface.
- **Untested changes:** code splits the source diff into its parts (hunks), undoes each
  one on its own, and runs the suite. A part whose undoing leaves every test passing is
  something no test needs: extra behavior, or behavior the tests miss. This works the
  same in every language, with no coverage tool. A line that only declares a test module
  is left out.
- Criteria the proof step (8a) found unproven, and guard tests that were dropped.

## Input packet

- The CR and criteria
- The planned tests, with what happened to each (red, guard, already passing, dropped),
  and for each new-behavior test whether it fails on the original source
  (`fails_without_change`, from step 8a). "Already passing" means an earlier test's
  change had already made it pass when it was written; the packet once said "passed with
  no change", and the reviewer read that as "passed before the change" (finding 35).
- The code checks' results, with each untested change numbered
- The diff, source and tests (at most 1,200 lines)

## Output

Per criterion: covered or not, and by which tests. Behavior the diff adds that no
criterion asks for. A decision for each untested change: `no_behavior`, `needed` (asked
for, but no test can see it), `unrequested` or `needs_test`. A summary.

## Tools

None.

## Rules in its prompt

- Judge against the criteria, not against taste.
- A test covers a criterion only if it would fail were the criterion not met.
- Refactors with no behavior change, and tests, are not unrequested changes.

## Checked by code

Every criterion is answered once, by tests that exist in the plan; every untested change
is decided once. A reply that breaks these is sent back with the problems, up to 3 times.

Code, not the agent, sets the verdict, written to `10-review.json`. It fails if the suite
fails, a green step changed tests, a file outside the surface changed, a criterion is not
covered, the reviewer lists unrequested behavior, or an untested change is `unrequested`
or `needs_test`. A failed review stops the run (exit 2) with its reasons, instead of
opening a pull request.

# Reviewer

**Step:** 10. Review — see [pipeline](../pipeline.md)

**Job:** Checks the change does what the CR asked, no more and no less.

## Input packet

- The CR and criteria
- The full diff
- The test plan and the code checks' results

## Output

`review.json`: per criterion, covered or not and by which test; anything done that was not asked; a verdict.

## Tools

None.

## Rules in its prompt

- Judge against the criteria, not against taste.
- Name the test that covers each criterion, or say none does.

## Checked by code

A failing verdict stops the run with the findings instead of opening a pull request.

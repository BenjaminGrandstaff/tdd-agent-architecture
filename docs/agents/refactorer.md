# Refactorer

**Step:** 9. Refactor (optional) — see [pipeline](../pipeline.md)

**Job:** Tidies the code the run changed, while every test passes.

## Input packet

- The CR
- The source files the run changed (never tests), as a diff with 30 lines of context

## Output

Edits to those files (`path`, `old`, `new`), or none: "already clean" is a good answer.

## Tools

None. Code applies the edits and runs the build and suite.

## Rules in its prompt

- Only the changed code and what it directly duplicates: duplication the change added,
  new names, needless new structure.
- No behavior change: same results, errors, output and public signatures as callers use
  them. No tests, no reformatting of untouched code, no new features or error handling.

## Checked by code

- Edits may touch only the source files the run changed.
- After the edits, the build and the whole suite must pass; if not, code undoes them and
  sends the reason back, up to 3 times.
- A refactor that never passes is dropped, not fatal: the untidied change stands.
- An accepted refactor is committed as `refactor: tidy the change`, and recorded in
  `09-refactor.json`.
- Tests passing cannot prove behavior is unchanged, so the review that follows checks the
  refactored code: a refactor that adds behavior no test needs shows up there as an
  untested change.

Lint and format checks are not built yet: no case's repo has a lint command.

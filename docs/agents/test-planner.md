# Test planner

**Step:** 6. Test plan — see [pipeline](../pipeline.md)

**Job:** Plans the tests, in order, each tied to a criterion.

## Input packet

- Criteria and change surface
- Signatures of the symbols to change
- One existing test file next to them, in full, as a style example
- The test framework and test command

## Output

`test-plan.json`: ordered tests, each with id, criterion, file, name, what it asserts, and why it fails today.

## Tools

`show_symbol(name)`, read-only, at most 5 calls.

## Rules in its prompt

- One behavior per test; simplest first, so each green step is small.
- Follow the example file's framework, fixtures and naming.
- Never plan a test that needs a network, real services or the real clock; plan a fake instead.

## Checked by code

Code checks every criterion has a test and every file is a test file.

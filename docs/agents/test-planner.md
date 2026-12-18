# Test planner

**Step:** 6. Test plan — see [pipeline](../pipeline.md)

**Job:** Plans the tests, in order, each tied to a criterion.

## Input packet

- The CR and the criteria
- Language, test framework, and where new test files go
- The list of files in the repo
- Every existing test file and test setup file, in full
- The source files in full, up to 60,000 characters; above that, signatures only

## Output

`test-plan.json`: ordered tests, each with id, criterion, file, name, what it asserts, and why it fails today.

## Tools

None; it replies with the plan as JSON, checked against the schema.

## Rules in its prompt

- One behavior per test; simplest first, so each green step is small.
- Follow the example file's framework, fixtures and naming.
- Never plan a test that needs a network, real services or the real clock; plan a fake instead.

## Checked by code

The plan matches the schema (with `inputs` and `symbols` required, and symbols as bare
names); ids are unique; every criterion has a test and every test names a real criterion;
every file is a test file the framework can run; each new-behavior test's file is named
after a source file, so the implementer has something to change; inputs are not empty. A
rejected plan goes back with the problems, at most 3 attempts.

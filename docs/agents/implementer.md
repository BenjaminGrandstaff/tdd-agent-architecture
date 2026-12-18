# Implementer

**Step:** 8. Green — see [pipeline](../pipeline.md)

**Job:** Changes source code so the failing test passes, without breaking others.

## Input packet

- The failing test and its trimmed output
- Bodies of the symbols in the change surface
- Signatures of what they call

## Output

Edits to source files.

## Tools

None. It replies with edits as JSON (`path`, `old`, `new`); code applies them, and allows only source files the test map ties to the test's target. See finding 7 in [findings](../findings.md).

## Rules in its prompt

- The least code that makes the test pass; no features the test does not need.
- Never edit tests. If the test seems wrong, stop and say why.

## Checked by code

Code runs the test, then the full suite. At most 3 attempts, then the run stops at this test.

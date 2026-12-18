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

`edit_source(path, old, new)` (non-test files in the change surface), `run_test(id)`, `show_symbol(name)`.

## Rules in its prompt

- The least code that makes the test pass; no features the test does not need.
- Never edit tests. If the test seems wrong, stop and say why.

## Checked by code

Code runs the test, then the full suite. At most 3 attempts, then the run stops at this test.

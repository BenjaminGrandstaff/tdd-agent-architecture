# Refactorer

**Step:** 9. Refactor (optional) — see [pipeline](../pipeline.md)

**Job:** Tidies the new code while every test passes.

## Input packet

- The run's diff
- The bodies it touches

## Output

Edits to source files.

## Tools

`edit_source`, `run_suite`.

## Rules in its prompt

- No behavior change; only names, duplication and structure.
- Small steps; each must keep the suite, linter and formatter passing.

## Checked by code

Code reverts any change that breaks the suite, lint or format.

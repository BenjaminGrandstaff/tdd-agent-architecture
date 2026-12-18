# Test writer

**Step:** 7. Red — see [pipeline](../pipeline.md)

**Job:** Writes one planned test that fails for the planned reason.

## Input packet

- The planned test
- Signatures of the code under test
- The style example
- On a retry: the previous attempt and its runner output

## Output

The test, written to the planned file.

## Tools

`write_test_file(path, content)` (test paths only), `run_test(id)`.

## Rules in its prompt

- Write only the planned test, and any fixture it needs in test files.
- It must fail on an assertion or on the missing symbol, not on a syntax or setup error.

## Checked by code

Code runs it: it must fail properly, and every baseline test must still pass. At most 3 attempts.

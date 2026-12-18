# Findings

Design changes found while refining, with the case that showed each. Newest first.

| # | Found by | Problem | Change |
|---|---|---|---|
| 7 | Level 1, first agent runs | The agent pages gave the test writer and implementer tools (`write_test_file`, `run_test`). With small packets they did not need them: one reply with edits, judged by code, was accepted first time in 3 of 3 runs. | Agents get **no tools**: they reply with edits as JSON (`path`, `old`, `new`), and code applies them, enforces which files each may touch, and runs the checks. Retries carry the check's reason and output. Tools come back only if a level shows a need. |
| 6 | Level 1, first agent runs | `claude -p` normally sends Claude Code's own instructions and tools with every call. | With `--tools ""`, our own `--system-prompt`, no settings and an empty working folder, each call's whole input was 1,900-2,500 tokens, almost all of it our packet. |
| 5 | Level 1, check tests | A test with a syntax error (a missing comma) passed the red check: GCC reports only the planned "too many arguments" error and hides the syntax error behind it. | No check at red can see it in a compiled language. The green check now sends a build failure inside a test file back to the test writer (`back_to_red`) instead of charging the implementer. |
| 4 | Level 1, replay | The third planned test (empty name with a salutation) already passed after the first green step, so the red check would reject it. | New verdict `already_passing`: accepted with no green step. Planned tests are ordered, so later tests are often covered by earlier fixes. |
| 3 | Level 1, writing the repo map | The test map, plan and checks used paths from the repo root in some places and from the project folder (`example/`) in others; compiler errors give absolute paths. | Every path is relative to the case's project folder; compiler paths are normalized. |
| 2 | Level 1 example, by hand | In C++, a test calling a function signature that does not exist yet stops the whole test program from compiling, so "baseline tests still pass" cannot be checked at red. | Red check for compiled languages: the build must fail only in the new test, on the planned symbol; baseline tests are checked at green. |
| 1 | Level 1 example, by hand | "The default stays Hello" deserves a test, but it passes before any change, so the red step would reject it. | New test kind `guard`: must pass at red, protects existing behavior, has no green step. |

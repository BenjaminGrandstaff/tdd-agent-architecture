# Findings

Design changes found while refining, with the case that showed each. Newest first.

| # | Found by | Problem | Change |
|---|---|---|---|
| 2 | Level 1 example, by hand | In C++, a test calling a function signature that does not exist yet stops the whole test program from compiling, so "baseline tests still pass" cannot be checked at red. | Red check for compiled languages: the build must fail only in the new test, on the planned symbol; baseline tests are checked at green. |
| 1 | Level 1 example, by hand | "The default stays Hello" deserves a test, but it passes before any change, so the red step would reject it. | New test kind `guard`: must pass at red, protects existing behavior, has no green step. |

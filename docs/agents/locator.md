# Locator

**Step:** 5. Locate — see [pipeline](../pipeline.md)

**Job:** Picks which files and symbols each criterion will change or add.

## Input packet

- The criteria
- Candidate files ranked by code search, with their symbols' signatures and doc comments (no bodies)
- The test map for those files

## Output

`change-surface.json`: per criterion, files and symbols to change or add, and the test file that covers each.

## Tools

`show_symbol(name)`, read-only, at most 5 calls.

## Rules in its prompt

- Choose the smallest set of files that can meet the criteria.
- Prefer existing modules over new ones; say why when adding one.

## Checked by code

Code checks every listed file and symbol exists (or is marked new).

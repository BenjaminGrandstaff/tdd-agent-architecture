# Locator

**Step:** 5. Locate — see [pipeline](../pipeline.md)

**Job:** Picks which files and symbols each criterion will change or add.

## Input packet

- The change request and criteria
- Candidate files ranked by matches for code names and phrases from the request, with nearby source lines
- The tracked project files and test-directory convention

## Output

`change-surface.json`: per criterion, files and symbols to change or add, and the test file that covers each.

## Tools

The pipeline performs the search before calling the locator. The agent receives the excerpts in its packet.

## Rules in its prompt

- Choose the smallest set of files that can meet the criteria.
- Include every place that must change together: each exhaustive `match` on a changed
  enum, version constants, and non-code files such as settings.
- Prefer existing modules over new ones; say why when adding one.

## Results

Level 4 (a 132-file Rust crate): the code search ranks the four files the reference
changes in its top 12, and the locator picked exactly those four in 9 of 9 runs, including
both drawing label functions and the schema version constant. A first attempt that
leaves a criterion without a file is rejected and retried.

## Checked by code

Code requires a file entry for every criterion. Entries must point to project files
outside the test suite, and a file marked for change must exist. The planner and
implementer receive excerpts around the symbols named by the locator.

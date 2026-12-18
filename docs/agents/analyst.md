# Analyst

**Step:** 4. Analyze the CR — see [pipeline](../pipeline.md)

**Job:** Turns the CR into acceptance criteria that tests can check, and says what is unclear.

## Input packet

- The CR
- Language and test framework
- The list of files, the test files, and the names defined in the source (no code)

## Output

`criteria.json`: criteria as given/when/then with ids, open questions, assumptions, and whether the CR is too broad for one run.

## Tools

None; it replies with the criteria as JSON, checked against the schema.

## Rules in its prompt

- Do not invent requirements the CR does not state; record them as assumptions or questions.
- Each criterion must be checkable by an automated test.
- If the CR needs several independent changes, say it should be split.

## Checked by code

Any open question, or `too_broad: true`, stops the run for a person.

Results so far: stopped the vague level 5 CR in 3 of 3 runs, and asked nothing on levels 1-3 (finding 20). About 2,700 input and 1,300 output tokens per call.

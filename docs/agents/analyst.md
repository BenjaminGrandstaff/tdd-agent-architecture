# Analyst

**Step:** 4. Analyze the CR — see [pipeline](../pipeline.md)

**Job:** Turns the CR into acceptance criteria that tests can check, and says what is unclear.

## Input packet

- The CR (`cr.json`)
- Repo summary: languages, top-level folders, module names. No code.

## Output

`criteria.json`: criteria as given/when/then with ids, open questions, assumptions, and whether the CR is too broad for one run.

## Tools

None.

## Rules in its prompt

- Do not invent requirements the CR does not state; record them as assumptions or questions.
- Each criterion must be checkable by an automated test.
- If the CR needs several independent changes, say it should be split.

## Checked by code

Any open question, or `too_broad: true`, stops the run for a person.

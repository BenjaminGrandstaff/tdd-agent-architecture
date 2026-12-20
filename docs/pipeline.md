# Pipeline

A run takes a repository at a fixed commit and a change request (CR), and produces a
branch and a pull request, or stops with a reason. Steps marked **code** are
deterministic programs. Steps marked **agent** call a model, but code builds their
input and checks their output.

```
 1 Intake ─▶ 2 Repo map ─▶ 3 Baseline ─▶ 4 Analyze CR ─▶ [person approves]
                                              │
 5 Locate ─▶ 6 Test plan ─▶ ┌──────────── for each planned test ───────────┐
                            │ 7 Red: write test ─▶ run: must fail properly │
                            │ 8 Green: implement ─▶ run: test, then suite  │
                            └──────────────────────────────────────────────┘
                                              │
                         9 Refactor (optional) ─▶ 10 Review ─▶ 11 Output
```

## Run folder

Every run writes to its own folder, one file per step, each checked against its schema:

```
runs/<run-id>/
  01-cr.json            02-repo-map.json      03-baseline.json
  04-criteria.json      05-change-surface.json 06-test-plan.json
  07-red/<test-id>.json 08-green/<test-id>.json 09-attempts.json
  09-proof.json
  09-refactor.json      10-review.json        11-output.json
  usage.jsonl           (tokens, time and attempts per agent call)
```

A step that finds its output file already valid is skipped, so a run can be resumed or
re-run from any step.

## Steps

### 1. Intake (code)
- **In:** CR text (issue, ticket or file) and repo URL + commit.
- **Out:** `cr.json` ([schema](../schemas/cr.schema.json)): title, body, links, the
  commit, and a working copy checked out at it.

### 2. Repo map (code)
- **Out:** `repo-map.json` ([schema](../schemas/repo-map.schema.json)):
  - Languages, and build, test and lint commands, found from CI config, Makefile,
    package manifests and the README, in that order of trust.
  - File tree, minus vendored and generated files.
  - Symbol index (tree-sitter): every public type and function with its signature and
    location.
  - Test map: which test files cover which source files, from naming conventions, and
    from coverage data where the language supports it.
  - Built so far: CMake/CTest (C++), pytest (Python) and Cargo (Rust). For Rust, inline
    test modules in their own files (`src/**/tests.rs`) are tests, run with the library;
    a new `src/<module>/tests.rs` is declared in its parent module by code.
- **No tests yet:** a Python repo with no tests gets a minimal pytest setup, committed on
  its own as `test: add a pytest setup (bootstrap)`: a `conftest.py` whose `load_script`
  fixture imports scripts (with or without `.py`), and one smoke test per script, so the
  baseline has something to run. It goes in `tests/`, or `tests/unit/` if `tests/`
  already holds other files. Done so far: C++ with CMake and CTest, and Python with
  pytest (found from `.py` files and Python shebang lines).
- **Fails if:** no test command can be found and none can be set up. The run stops and
  asks for one.

### 3. Baseline (code)
- Builds and runs the full test suite, records the results and timing.
- **Out:** `baseline.json` ([schema](../schemas/test-run.schema.json)).
- **Fails if:** existing tests fail. TDD needs a passing start; the run stops and
  reports the failing tests. Known-flaky tests can be listed to ignore.

### 4. Analyze the CR (agent: [analyst](agents/analyst.md))
- **In:** the CR, and a repo summary: languages, top-level layout, module list, no code.
- **Out:** `criteria.json` ([schema](../schemas/criteria.schema.json)): acceptance
  criteria as given/when/then, each with an id, plus open questions and assumptions.
- **Gate:** if there are open questions, or the CR is judged too broad, the run stops
  for a person. Otherwise a person may still be asked to approve the criteria
  (configurable).

### 5. Locate (code, then agent: [locator](agents/locator.md))
- **Code:** searches the source files (`git grep`) for the names in the CR and criteria
  (code spans, `CamelCase`, `snake_case`, `CONSTANTS`) and for two-word phrases from the
  CR spelled as code (`schema version` finds `CURRENT_SCHEMA_VERSION`), and ranks files by
  how many names each contains, at most 12.
- **Agent:** sees the candidates' matching lines with a little context, with no tools, and
  picks the files and symbols to change or add, per criterion, including every place
  that must stay in step (each `match` on an enum, version constants).
- **Check (code):** every criterion has an entry; files exist and are not tests.
- **Out:** `change-surface.json` ([schema](../schemas/change-surface.schema.json)).

### 6. Test plan (agent: [test planner](agents/test-planner.md))
- **In:** criteria, change surface, the matching existing test files' names and one
  of them in full as a style example, and the test framework.
- **Out:** `test-plan.json` ([schema](../schemas/test-plan.schema.json)): an ordered
  list of tests, each with an id, the criterion it covers, the file it goes in, what it
  asserts, and why it should fail today.
- **Check (code):** every criterion has at least one test; files are test files.

### 7. Red (agent: [test writer](agents/test-writer.md), checked by code)
For the next planned test:
- **Agent** writes the test. It may only create or edit test files.
- **Code** runs that test alone, and accepts a `new_behavior` test only if:
  - it **fails**, with an assertion failure or a "not found" for the symbol the plan
    says is missing, not a syntax, import or fixture error, and
  - every test that passed at baseline still passes.
- **Compiled languages:** a test that calls a symbol that does not exist yet stops its
  whole test target from building, so the baseline tests in that target cannot run.
  There, "fails properly" means the build fails only in the new test, and only on the
  planned symbol; the baseline tests are checked at the green step instead.
- **Guard tests** (`kind: guard`) protect behavior the CR must not break. They must
  **pass** at this step, are committed as `test: <test-id> (guard)`, and have no green
  step.
- A `new_behavior` test that **already passes** is accepted as `already_passing`, with
  no green step: an earlier green step covered it (in level 1, the empty-name test passes
  once the salutation exists). It is committed as `test: <test-id> (already passing)`.
  Whether it proves anything is checked at step 8a.
- On rejection, the failure output goes back to the agent; at most N attempts.
- **Out:** `07-red/<test-id>.json`, and a commit `test: <test-id> (red)`.

### 8. Green (agent: [implementer](agents/implementer.md), checked by code)
- **Agent** changes source files to make the failing test pass. It cannot edit tests.
- **Code** runs the test, then the full suite; both must pass.
- On failure, the output goes back to the agent; at most N attempts. If it still fails,
  the run stops at this test and reports, keeping all earlier commits.
- If the build fails **inside a test file**, the test is at fault, not the fix: in
  compiled languages an error in the test can hide behind the missing symbol at red. The
  verdict is `back_to_red`; the test returns to the test writer, and the implementer is
  not charged an attempt.
- **Out:** `08-green/<test-id>.json`, and a commit `feat: <test-id> (green)`.

Steps 7 and 8 repeat for each planned test, in plan order.

### 8a. Proof (code)
- Every criterion with new-behavior tests needs one that fails without the change. A
  test that went red at its own red step does. For the rest, code undoes the whole
  source diff (keeping the tests and any test-module declaration), builds, runs the
  suite once, and reads each test's outcome by its function name (pytest, cargo; CTest
  reports only whole targets, and a target that no longer builds counts as failing).
- A criterion whose tests all still pass is unproven: the run stops (exit 2) for a
  person, since the criterion may already be met or its tests need other inputs.
- **Out:** `09-proof.json`: each criterion and how it is proven, and each rerun test's
  outcome on the original source. The reviewer gets these as facts.

### 9. Refactor (agent: [refactorer](agents/refactorer.md), optional)
- Only with every test passing, and only the source files the run changed.
- **Agent:** sees the run's source diff with context, and replies with edits or none.
- **Check (code):** the build and whole suite must still pass; otherwise the edits are
  undone and retried, and after 3 tries dropped (the step is optional). Accepted edits
  are committed as `refactor: ...`. Grading reverts them with the green commits.
  (No linter or formatter yet: no case's repo has one.)

### 10. Review (code, then agent: [reviewer](agents/reviewer.md))
- **Code:** the full suite, no test files changed by green steps, no files changed
  outside the change surface, and untested changes: each part of the source diff is
  undone on its own and the suite rerun, and a part no test notices is reported. (Lint
  is not checked yet: no case's repo has a lint command.)
- **Agent:** compares the diff with the criteria, names the tests that cover each, lists
  any behavior the CR did not ask for, and decides what each untested change is.
- **Verdict (code):** from the checks and the reviewer's answers; see
  [reviewer](agents/reviewer.md).
- **Out:** `review.json` ([schema](../schemas/review.schema.json)). A failed review
  stops the run, with its findings, instead of opening a pull request.

### 11. Output (code)
- Pushes the branch and opens a pull request whose description is the criteria, the
  test plan and the review, linking each test to its criterion.

## Limits for every agent call

- A token budget, a cap on tool calls, and a wall-clock timeout, set per agent.
- A cap on attempts per step, after which the run stops with a reason.
- Each call is logged to `usage.jsonl`: input, cached and output tokens, time, attempts.

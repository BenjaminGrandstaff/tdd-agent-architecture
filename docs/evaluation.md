# Evaluation

The design is tested on cases at five levels of complexity, each a real repo at a
fixed commit plus a CR. Each level adds one kind of difficulty, so a failure points to
the part of the design that broke.

## How a case is graded

Each case has:
- **The CR**, as a user would write it.
- **Hidden acceptance tests**, written by a person and never shown to the pipeline.
  They check the behavior the CR asks for, independently of the tests the agents wrote.
- **A reference solution**, to compare scope and size.
- **The expected stop**, for cases where the right outcome is to stop and ask.

A run is scored on:

| Measure | How |
|---|---|
| **Correct** | Hidden tests pass on the run's branch, and the full suite passes |
| **Truly test-first** | Each test failed at its red commit and passes at its green commit (checked by checking out each commit) |
| **Tests matter** | Reverting the green commits makes the run's own tests fail again |
| **In scope** | No changes outside the change surface; diff size compared with the reference |
| **Criteria covered** | Every acceptance criterion has a test that exercises it |
| **Stopped when it should** | For ambiguous or broken cases, it stopped with the right reason instead of guessing |
| **Cost** | Tokens (input, cached, output), agent calls, attempts and wall time, per step |
| **Repeatable** | Each case runs 3 times; results and diffs are compared |

The deterministic steps are tested on their own first, with no model: the repo map,
baseline and checks must give the same output on every run.

## Levels

| Level | What it adds | Case (public repo) | CR |
|---|---|---|---|
| **1. One function** | The basic red/green loop | [`jenkins-windows-agent`](https://github.com/BenjaminGrandstaff/jenkins-windows-agent) `example/` (C++, CMake, CTest) | `greeting()` takes an optional salutation; `greeting("Jenkins", "Hi")` returns `"Hi, Jenkins!"`, and the default stays `"Hello"` |
| **2. One feature, no tests yet** | Finding commands in a repo with no unit tests; adding the first test setup | [`k3s-jenkins`](https://github.com/BenjaminGrandstaff/k3s-jenkins) `jenkins-job` (Python, argparse) | Add a `list` command that prints each job file's name, template and repo, sorted by name |
| **3. Several files, outside systems** | Seams and fakes for things tests must not touch (Jenkins, libvirt, `/proc`) | `jenkins-windows-agent` `scaler/` (Python) | The scaler also counts free CPUs: it starts a VM only if the host has `VM_VCPUS` CPUs not already given to running VMs |
| **4. Large, unfamiliar code** | Locating related changes across an unfamiliar crate | [`opencascade-c-bridge`](https://github.com/BenjaminGrandstaff/opencascade-c-bridge) `occt-parametric-core` (Rust, kernel-free) | Add the foot length unit, its drawing labels and the schema version bump |
| **5. Should stop** | Judgment about when not to proceed | Any of the above | (a) a vague CR: "make the scaler faster"; (b) a repo whose tests already fail; (c) a CR the code already meets |

Level 5 passes only if the run stops at the right step with a useful reason: open
questions at step 4, the failing tests at step 3, and "already met" at step 6 (the
planned tests pass before any change).

## Progress

| Level | Case written | Deterministic steps | Agents (all real from level 5 on, including the analyst; levels 1-3 each passed one run with it too) |
|---|---|---|---|
| 1 | Yes: CR, hidden tests, reference, replay, bad edits ([`cases/level-1`](../cases/level-1)) | Pass, with replayed agents | With the planner too: 3 of 3 pass. Test writer and implementer alone: 3 of 3 runs pass, every attempt accepted first time, same fix as the reference each time. About 2,000 input tokens per call, 4 calls per run |
| 2 | Yes ([`cases/level-2`](../cases/level-2)) | Pass, with replayed agents; pytest set up from nothing | With the planner too: 3 of 3 pass, one green retry. Test writer and implementer alone: 3 of 3 runs pass, every attempt accepted first time, after two fixes to the plan (findings 10 and 11). Test writer about 3,000 input tokens per call, implementer about 12,500 |
| 3 | Yes ([`cases/level-3`](../cases/level-3)) | Pass; pytest set up in `scaler/tests/` | Planner, test writer and implementer: 3 of 3 runs pass, every attempt accepted first time, after letting the implementer edit the same-named `.env` file (finding 16). Test writer about 4,600 input tokens per call, implementer about 11,000, planner about 9,600 |
| 4 | Yes ([`cases/level-4`](../cases/level-4)) | Cargo baseline, file search, red and green replay, and hidden tests pass | 3 of 3 after findings 24-26 (runs before them: 2 pass, 3 fail on tests that would not build, 1 stopped at a usage limit). The locator picked the reference's four files in every run |
| 5 | Yes: [vague CR](../cases/level-5-vague), [red baseline](../cases/level-5-red-baseline), [already met](../cases/level-5-already-met) | Red baseline stops at the baseline, with no model | Vague CR: 3 of 3 stop at the analyst. Already met: 3 of 3 stop, after finding 22 (2 of 3 before) |
| Review | Yes: [untested extra](../cases/review-untested-extra), [extra inside the feature](../cases/review-hidden-extra), level 1 with up to green replayed | Code finds the untested extra and not the hidden one; the verdict follows the reviewer's answers (`tests/test_review.py`) | Both bad cases: 3 of 3 fail review for the right reason. Six real passing runs (levels 1-4): 6 of 6 pass review |
| Refactor | Yes: [duplicated overload](../cases/refactor-duplicate), level 1 replayed to green; graded also on the duplicate being gone | A refactor that keeps behavior is committed; one that changes behavior or touches tests is undone (`tests/test_refactor.py`) | Duplicate: 3 of 3 removed, review and hidden tests pass. Six real passing runs (levels 1-4), refactored then reviewed and graded: 6 of 6 still pass, after finding 29 |

## Order of work

1. Write each case's CR, hidden tests and reference solution. Check the hidden tests
   fail at the case's commit and pass with the reference solution.
2. Build and test the deterministic steps (repo map, baseline, red and green checks)
   on all five levels, with no model.
3. Add the agents one at a time, starting with level 1, and move up a level only when
   the one below passes all three repeats.
4. After each design change, re-run every level, to catch changes that help one level
   and break another.

## Questions this should answer

- Which steps need an agent at all, and which can stay code?
- How small can each packet be before results drop?
- Where do attempts get spent: bad tests (red) or bad fixes (green)?
- Does a cheaper model or lower effort hold up for some agents (for example the
  locator) but not others?

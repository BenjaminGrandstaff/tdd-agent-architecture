# Choosing models per agent

Which model each agent uses is decided by a fixed procedure, not by judgment. The models
vary from run to run; the procedure, and the decision it makes from the recorded runs,
do not.

## Principle

A cheaper model is tried first where **code checks every reply**: the test writer (the red
check), the implementer (build and suite) and the refactorer (suite; optional anyway).
There a wrong reply costs a retry, and the retry escalates to the stronger model.

The agents whose mistakes no check catches keep the strongest model until an experiment
that exercises those mistakes says otherwise: the analyst (whether to stop), the test
planner (findings 10, 11 and 22 were its mistakes, caught only by hidden tests) and the
reviewer (the last check).

## Model ladders

`config/models/<name>.json` gives each agent a ladder: the model for attempt 1, attempt 2
and so on, the last used for later attempts. `default.json` is what runs use; `TDD_MODELS`
picks another. Every call's model, attempt and config go in `usage.jsonl`.

## Procedure

1. Write the candidate config. Commit it, and any change to this procedure or to
   `tools/decide.py`, **before** running it.
2. Run the matrix with `tools/sweep.py`: the same cases and at least 3 runs per case for
   the baseline and for the candidate, with the same pipeline code. Crashed runs and runs
   cut off by a usage limit are not data; they are rerun.
3. Run `tools/decide.py <baseline> <candidate>`. Its verdict is the decision:
   - **Rule 1, quality:** for every case, the candidate's failure rate is no higher than
     the baseline's. A run fails if grading fails: hidden tests, suite, tests that matter,
     review, or a wrong stop.
   - **Rule 2, cost:** the mean cost per run, summed over the cases (each case counts
     once), is at most 90% of the baseline's. The margin is above the run-to-run variation
     seen so far (about 10% for one case, less over the matrix).
   - **INSUFFICIENT** if any case has fewer than 3 runs on either side.
4. On ACCEPT, the candidate's ladders are copied into `default.json` in a commit that
   includes the decide output. On REJECT, nothing changes. Either way the sweep results
   (`evals/<name>/results.json`) and the verdict are committed and listed below.
5. The new default becomes the baseline for the next experiment.

## Experiments, in order

Each runs only if the one before it was accepted, since each builds on the last default.

| # | Candidate | Matrix | Verdict |
|---|---|---|---|
| 1 | [`cheap-builders`](../config/models/cheap-builders.json): test writer and implementer on Sonnet 5.5, Opus 5.5 on retries | Levels 1-4, 3 runs each | **Reject** ([results](../evals/exp1-cheap-builders/decision.txt)): level 3 failed 2 of 3 (baseline 0 of 3). Cost would have been 65% of baseline |
| 2 | Test writer and implementer on Haiku 5.5, Opus 5.5 on retries | Levels 1-4, 3 runs each | Not run: 1 was rejected |
| 3 | Locator and refactorer on the cheapest model accepted in 1 or 2 | Levels 1-4, 3 runs each | Not run: 1 was rejected |

### Experiment 1 in detail

Levels 1, 2 and 4 passed 3 of 3 at 61-78% of the cost. Level 3 failed twice:

- The plan allowed the setting to be documented as a commented line (`#RESERVE_CPUS=2`);
  the Sonnet implementer wrote that, while every Opus run followed the file's convention
  of active lines, which the hidden test requires (finding 34).
- The reviewer stopped a run because a guard test checked only the start of a message
  the plan said to check exactly. That test was written by Opus, on the retry after
  Sonnet's attempt was rejected; the rule counts the run as failed all the same.

Where the money went: the test writer cost $0.47 per run on Opus and $0.20 on Sonnet
first; the implementer $0.18 and $0.08. Sonnet's first replies were accepted by code as
often as Opus's (91 of 95 test-writer tasks, 30 of 30 implementer tasks): the checks
passed what the hidden tests and the reviewer then failed. Code acceptance alone is not
enough evidence for a cheaper model; the hidden tests are.

### Experiment 1b: fix the cause, then retry

Registered before running. The pipeline change: the planner's asserts name exactly one
result, following an existing file's convention, and the test writer asserts exactly
what the plan says (finding 34). Then:

1. `evals/baseline-2`: the default config on the new code, levels 1-4, 3 runs each.
   The fix is kept only if `decide.py --quality-only evals/baseline evals/baseline-2`
   accepts (no case fails more often than before the fix); otherwise it is reverted and
   1b stops.
2. `evals/exp1b-cheap-builders`: the `cheap-builders` config on the new code, levels 1-4,
   3 runs each, decided by `decide.py evals/baseline-2 evals/exp1b-cheap-builders`, both
   rules, as for experiment 1.

| Step | Verdict |
|---|---|
| Fix kept (baseline-2 against baseline) | **Reject** ([results](../evals/baseline-2/decision.txt)): with Opus everywhere, level 3 failed 1 of 3 (0 of 3 before). The fix is reverted, and 1b stops |
| 1b: cheap-builders against baseline-2 | Void: it would have been ACCEPT ([results](../evals/exp1b-cheap-builders/decision.txt), 78% of the cost, the same pass rates as baseline-2), but it counted only if the fix was kept |

Every level 3 failure in 1b, on either model, was the reviewer stopping a run because it
judged a criterion's only test to have passed before the change. Two of the three level 3
review failures across experiments 1 and 1b were false alarms caused by how the packet
described those tests (finding 35).

### Pipeline change 2: proof step, then experiment 1c

Registered before running. The pipeline change (finding 35): step 8a runs each
new-behavior test against the original source and stops a run if a criterion has no test
that fails there; the reviewer gets those outcomes as facts. Since the reviewer changed,
the matrix adds the review cases (`review-untested-extra`, `review-hidden-extra`: the
real reviewer on replayed bad changes, which must stop at review). The level 5 stop cases
stop before step 8a, so this change cannot reach them. Then:

1. `evals/baseline-3`: the default config on the new code, levels 1-4 and the two review
   cases, 3 runs each. The change is kept only if
   `decide.py --quality-only evals/baseline-r evals/baseline-3` accepts, where
   `evals/baseline-r` is `evals/baseline` plus the earlier runs of the review cases;
   otherwise it is reverted and the rest stops.
2. `evals/exp1c-cheap-builders`: the `cheap-builders` config on the new code, the same
   matrix, decided by `decide.py evals/baseline-3 evals/exp1c-cheap-builders`, both rules.

| Step | Verdict |
|---|---|
| Change kept (baseline-3 against baseline-r) | **Accept** ([results](../evals/baseline-3/decision.txt)): 18 of 18 runs passed, level 3 included; the review cases still stop at review |
| 1c: cheap-builders against baseline-3 | Pending |

A change to the analyst, planner or reviewer needs a matrix that includes the cases
built to catch their mistakes: the level 5 stop cases and the review cases.

The baseline for experiment 1 is the default config's runs after the cost changes
(`evals/baseline`): the runs already made with that code, and one more per case so each
has 3.

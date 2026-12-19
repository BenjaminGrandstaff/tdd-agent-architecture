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
| 1 | [`cheap-builders`](../config/models/cheap-builders.json): test writer and implementer on Sonnet 5.5, Opus 5.5 on retries | Levels 1-4, 3 runs each | Pending |
| 2 | Test writer and implementer on Haiku 5.5, Opus 5.5 on retries | Levels 1-4, 3 runs each | Not run |
| 3 | Locator and refactorer on the cheapest model accepted in 1 or 2 | Levels 1-4, 3 runs each | Not run |

A change to the analyst, planner or reviewer needs a matrix that includes the cases
built to catch their mistakes: the level 5 stop cases and the review cases.

The baseline for experiment 1 is the default config's runs after the cost changes
(`evals/baseline`): the runs already made with that code, and one more per case so each
has 3.

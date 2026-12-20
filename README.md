# TDD agent architecture

Design for a system that takes a code base and a change request (CR), and implements
the change test-first: it writes a failing test, makes it pass, and repeats, ending with
a branch and a pull request.

This repo holds the architecture only, no implementation yet. It is meant to be refined,
then tested at several levels of complexity before code is written for each step.

## Principles

1. **A deterministic pipeline runs the process.** Ordinary code decides the order of
   steps, builds every input, runs every test, and decides pass or fail. Agents are
   used only for steps that need judgment.
2. **Small, prepared context.** Each agent gets a packet built for its one job:
   signatures, the relevant snippets and one example. It does not explore the repo. If
   it needs more, it asks through one narrow tool.
3. **Narrow agents with narrow tools.** Each agent has a short prompt and only the
   tools its job needs. The harness enforces the TDD rules: the test writer can only
   write tests, the implementer cannot change tests, and the analyst and planner cannot
   run anything.
4. **Code judges, not the model.** A test passes or fails because it ran. Failures go
   back to the agent as concrete output, with a cap on attempts.
5. **Fixed formats between steps.** Every agent answers in a JSON format checked
   against a schema in [`schemas/`](schemas/), so each step can be tested and replaced
   on its own.
6. **Every step leaves a file.** A run is a folder of step outputs: it can be resumed,
   inspected, replayed and compared between runs.
7. **Ask a person early.** After the CR is analyzed, a person can approve the
   acceptance criteria before any code is written. That is the cheapest place to catch
   a misunderstood request.

## Contents

| File | What it covers |
|---|---|
| [`docs/pipeline.md`](docs/pipeline.md) | The steps, what each takes and produces, and the red/green loop |
| [`docs/agents/`](docs/agents/) | One page per agent: job, input packet, output, tools, limits |
| [`docs/context.md`](docs/context.md) | How each agent's input packet is built and kept small |
| [`docs/evaluation.md`](docs/evaluation.md) | How the design is tested, at five levels of complexity |
| [`docs/orchestration.md`](docs/orchestration.md) | What runs the steps: a script, Jenkins on k3s, Apache NiFi or Argo |
| [`docs/model-selection.md`](docs/model-selection.md) | How each agent's model is chosen: a fixed procedure and rule, applied by `tools/decide.py` |
| [`docs/findings.md`](docs/findings.md) | Design changes found while refining, and the case that showed each |
| [`schemas/`](schemas/) | JSON Schemas for the files passed between steps |
| [`examples/`](examples/) | Step files written by hand for evaluation cases, checked against the schemas |
| `validate.py` | Checks the schemas, and every example against its schema; runs in CI |
| [`pipeline/`](pipeline/) | The deterministic steps so far: intake, repo map, baseline, and the red and green checks |
| [`cases/`](cases/) | Evaluation cases: the CR, hidden tests, reference solution, replayed agent work and bad edits |
| [`tests/`](tests/) | Tests of the deterministic steps on the cases, with no model; run in CI |

## Running the cases

Needs Python 3.12+, Podman and Universal Ctags. Builds and tests run in containers with no
network. For Rust, Cargo dependencies are fetched before the baseline.

```sh
podman build -t tdd-cpp images/cpp
podman build -t tdd-python images/python
podman build -t tdd-rust images/rust
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pipeline replay --run runs/l1 --case cases/level-1   # whole case, agents replayed
.venv/bin/python -m pipeline run --run runs/l1a --case cases/level-1     # planner, test writer, implementer are real agents
.venv/bin/python -m pipeline replay --run runs/l4-replay --case cases/level-4
.venv/bin/python -m pipeline run --run runs/l4-live --case cases/level-4
.venv/bin/python -m pytest tests                                         # checks and retries, no model needed
```

`run` calls the model through `claude -p` (Claude Code, signed in), with no tools and the
pipeline's own system prompt; `pipeline/llm.py` is the only file that calls a model.
Token use per call goes to `runs/<run>/usage.jsonl`. Set `TDD_MODEL` or `TDD_EFFORT` to
change the model or effort, or `TDD_MODEL_<AGENT>` / `TDD_EFFORT_<AGENT>` for one agent
(for example `TDD_MODEL_TEST_WRITER`). `replay` stands in for the agents with hand-written work from `cases/level-1/replay/`, so
the code steps are tested before any model is involved. Each step writes its file to the
run folder (`runs/l1/`), and the working copy is in `runs/l1/work/`.

The [Jenkinsfile](Jenkinsfile) runs in Jenkins on k3s (see
[k3s-jenkins](https://github.com/BenjaminGrandstaff/k3s-jenkins)) in a Podman pod: it builds
the three images and runs the schema check and the code-only tests for every level, with
no credentials. Ticking `RUN_AGENTS` also runs the cases with real agents; that needs a
Jenkins "Secret text" credential named `anthropic-api-key`, billed to that key.
`tools/summary.py runs` prints each run's result, calls and tokens.

## Status

- **Level 1, deterministic steps: done.** Intake, repo map, baseline and the red and green
  checks run the case end to end with replayed agents, and pass the hidden tests. Tests
  check they reject bad agent work: a syntax error, an unplanned symbol, source edits at
  red, test edits at green, and a fix that breaks existing behavior.
- **Level 1, agents: done.** The test writer and implementer pass 3 of 3 runs, each
  attempt accepted first time, with the same fix as the reference. Tests drive the retry
  loop with a scripted model: rejected edits, a test sent back to the test writer, and
  giving up after 3 attempts.
- **Level 2: done.** The pipeline sets up pytest in a repo with no unit tests, and the
  agents add `jenkins-job list`: 3 of 3 runs pass. Getting there took two changes to the
  test plan, found by the hidden tests: inputs that rule out shortcuts, and exact input
  data in the repo's real formats (findings 10 and 11).
- **Test planner: done.** With the planner, test writer and implementer all real, 6 of 6
  runs pass levels 1 and 2. Only the analyst is still hand-written.
- **Level 3: done.** The scaler's CPU check, in code and its `.env` settings file, with
  tests that fake Jenkins, libvirt and `/proc`: 3 of 3 runs pass, with no prompt tuned
  on this case. It needed one rule change: the implementer may edit non-code files named
  like the code (finding 16).
- **Level 5 and the analyst: done.** Every agent in use is now real. The pipeline stops
  when it should: a vague CR at the analyst (3 of 3), failing tests at the baseline, and
  a CR the code already meets after planning (3 of 3, after finding 22). With the real
  analyst, levels 1-3 still pass.
- **Level 4 and the locator: done.** A foot length unit in a 132-file Rust crate: the
  enum, both drawing label functions and the schema version. With every agent real, the
  last 3 of 3 runs pass, and the locator found the four files the reference changes in
  every run. It took four changes, all general: the test writer sees the definitions of
  the types it uses and the crate's import name; a test of a private function goes in a
  new `src/<module>/tests.rs`; and a guard test that cannot be written is dropped
  rather than failing the run (findings 24-26).
- **Reviewer: done.** Code checks the finished change, including undoing each part of
  the source diff to find changes no test needs; the reviewer agent then checks each
  criterion is really tested and nothing unrequested was added, and code sets the
  verdict. It passed 6 of 6 real runs that should pass, and failed 6 of 6 runs with
  unrequested behavior, including one only the agent could see (findings 27 and 28).
  About $0.05-0.13 per review.
- **Refactorer: done.** After green, it tidies only the lines the run changed; code keeps
  its edits only if the build and suite still pass, and the review then checks the
  result. It removed a duplicated overload in 3 of 3 runs, and on six real runs it left
  four alone and made two small renames, all still passing review and grading
  (findings 29 and 30). About $0.02-0.06 per run. Every agent in the design is now built.
- **Cost: cut by a third on level 4.** Context shared between calls now goes where
  `claude -p` caches it, and large-file excerpts and the planner's test files are
  trimmed (findings 31 and 32). A whole level 4 run, refactorer and reviewer included,
  costs $1.65-1.84 (was $2.76 without them); level 2 $0.89, level 3 $1.32, level 1 $0.35.
  Every run in the measurement passed. Per-agent models (`TDD_MODEL_<AGENT>`) are
  supported. Models are chosen by a fixed procedure ([model selection](docs/model-selection.md)):
  the first experiment, Sonnet 5.5 for the test writer and implementer, cut cost to 65%
  but failed level 3 twice in 3 runs, so it was rejected. A prompt fix for that failure also
  failed its own check (experiment 1b), so it was reverted; every agent stays on Opus 5.5.
  Most of those level 3 failures turned out to be review false alarms caused by how the
  pipeline described already-passing tests; a code proof step (each test run against the
  original source) replaces that judgment, and is waiting on its own registered check.
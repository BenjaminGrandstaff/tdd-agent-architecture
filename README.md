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
| [`docs/findings.md`](docs/findings.md) | Design changes found while refining, and the case that showed each |
| [`schemas/`](schemas/) | JSON Schemas for the files passed between steps |
| [`examples/`](examples/) | Step files written by hand for evaluation cases, checked against the schemas |
| `validate.py` | Checks the schemas, and every example against its schema; runs in CI |

## Status

Architecture draft. Next: refine it against the evaluation cases, then build and test
the deterministic steps before the agents.

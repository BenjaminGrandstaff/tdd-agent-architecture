# Orchestration

The pipeline's order is fixed, so it needs an orchestrator, not an agent. To keep that
choice open, every step is a plain command:

```
step <name> --run runs/<run-id>      # reads earlier step files, writes its own
```

A step reads its inputs from the run folder, writes one output file, and exits 0
(done), 1 (failed, with a reason in its output) or 2 (stopped for a person). Any
orchestrator that can run commands and branch on exit codes can drive it.

## Candidates

| Option | Fits because | Watch out for |
|---|---|---|
| **A script** | Simplest; best while the design is changing | No UI, retries or parallel runs unless written |
| **Jenkins on k3s** (already running here) | A pipeline stage per step, each in its own throwaway pod, which also sandboxes the tests the agents write | Pipelines are code, not a visual flow |
| **Apache NiFi** | Visual flow design; built-in queues, retries and back-pressure; provenance shows every input and output of every step, which suits the run folder idea | Built for streams of data, not long jobs on a git checkout; steps would run through process-execution processors; a heavy service to run for this alone |
| **Argo Workflows** (on k3s) | Each step a container, steps as a graph, retries and artifacts built in | Another system to install and learn |

## Recommendation

Start with a script, since the steps will change often while the evaluation runs.
Keep every step a command with files in and out, so moving to an orchestrator later
needs no change to the steps.

NiFi is worth a trial for **designing and watching** the flow: its canvas and
provenance make the step boundaries and their files easy to see and discuss. For
**running** many cases, Jenkins on the existing k3s cluster gives each step a clean,
throwaway pod, which matters because the pipeline runs code that agents wrote.

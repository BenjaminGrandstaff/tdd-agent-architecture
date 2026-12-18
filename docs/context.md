# Keeping context small

Each agent gets an input packet that code builds for its one job. The aim is that an
agent never needs to explore: what it needs is in the packet, and what is not in the
packet is not its concern.

## What goes in a packet

| Piece | Built from | Used by |
|---|---|---|
| Repo summary | Repo map: languages, top-level folders, module names | Analyst |
| Signatures | Symbol index: name, signature, doc comment, file and line | Locator, planner, writer, implementer |
| Snippets | The exact functions or types to change, with a few lines around them | Implementer, refactorer |
| Style example | One existing test file next to the code under change | Planner, writer |
| Failure output | The test runner's output, trimmed to the failing test | Writer, implementer |
| Diff | The run's changes so far | Reviewer |

## Rules

1. **Signatures before bodies.** Agents that decide *where* (locator, planner) see
   signatures only. Agents that change code see the bodies of what they change.
2. **One example, not a catalogue.** A single nearby test file shows the framework,
   fixtures and naming.
3. **Trim tool output.** Runner output is cut to the failing test's section, and every
   tool result has a size cap, keeping the start and end with a marker in between.
4. **Packets are files.** Each packet is written into the run folder before the call,
   so a step can be replayed with exactly the same input.
5. **A narrow way to ask for more.** Agents that need it get one read-only tool:
   `show_symbol(name)` returns a symbol's source from the index. Each request is
   logged, and frequent requests show which packets are missing something.
6. **Stable prefix for caching.** System prompt and tool definitions come first and do
   not change during a call; the packet follows. History within a call is only appended.

## Budgets

A first guess, to be replaced by measurements from the [evaluation](evaluation.md):

| Agent | Packet (tokens) | Tool calls |
|---|---|---|
| Analyst | ≤ 4k | none |
| Locator | ≤ 8k | `show_symbol` ≤ 5 |
| Test planner | ≤ 10k | `show_symbol` ≤ 5 |
| Test writer | ≤ 8k per test | write test file, run that test |
| Implementer | ≤ 15k per test | edit source, run that test |
| Reviewer | ≤ 20k | none |

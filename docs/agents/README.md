# Agents

Each agent does one judgment step. Code builds its input and checks its output.

| Agent | Step | Job | Tools |
|---|---|---|---|
| [Analyst](analyst.md) | 4. Analyze the CR | Turns the CR into acceptance criteria that tests can check, and says what is unclear. | None. |
| [Locator](locator.md) | 5. Locate | Picks which files and symbols each criterion will change or add. | None: code searches first and sends matching lines |
| [Test planner](test-planner.md) | 6. Test plan | Plans the tests, in order, each tied to a criterion. | None; replies with the plan |
| [Test writer](test-writer.md) | 7. Red | Writes one planned test that fails for the planned reason. | None; replies with edits |
| [Implementer](implementer.md) | 8. Green | Changes source code so the failing test passes, without breaking others. | None; replies with edits |
| [Refactorer](refactorer.md) | 9. Refactor (optional) | Tidies the code the run changed while every test passes. | None: replies with edits; code runs the suite |
| [Reviewer](reviewer.md) | 10. Review | Checks the change does what the CR asked, no more and no less. | None. |

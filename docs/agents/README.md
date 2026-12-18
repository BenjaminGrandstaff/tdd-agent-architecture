# Agents

Each agent does one judgment step. Code builds its input and checks its output.

| Agent | Step | Job | Tools |
|---|---|---|---|
| [Analyst](analyst.md) | 4. Analyze the CR | Turns the CR into acceptance criteria that tests can check, and says what is unclear. | None. |
| [Locator](locator.md) | 5. Locate | Picks which files and symbols each criterion will change or add. | `show_symbol(name)`, read-only, at most 5 calls. |
| [Test planner](test-planner.md) | 6. Test plan | Plans the tests, in order, each tied to a criterion. | `show_symbol(name)`, read-only, at most 5 calls. |
| [Test writer](test-writer.md) | 7. Red | Writes one planned test that fails for the planned reason. | `write_test_file(path, content)` (test paths only), `run_test(id)`. |
| [Implementer](implementer.md) | 8. Green | Changes source code so the failing test passes, without breaking others. | `edit_source(path, old, new)` (non-test files in the change surface), `run_test(id)`, `show_symbol(name)`. |
| [Refactorer](refactorer.md) | 9. Refactor (optional) | Tidies the new code while every test passes. | `edit_source`, `run_suite`. |
| [Reviewer](reviewer.md) | 10. Review | Checks the change does what the CR asked, no more and no less. | None. |

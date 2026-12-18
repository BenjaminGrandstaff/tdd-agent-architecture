# Let greeting() take a salutation

`greeting()` always says "Hello". Let callers choose the salutation:
`greeting("Jenkins", "Hi")` should return `"Hi, Jenkins!"`.

Existing calls with only a name must keep working and still say "Hello". An empty name
should still greet "world", whatever the salutation.

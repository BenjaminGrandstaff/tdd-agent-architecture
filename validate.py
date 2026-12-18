#!/usr/bin/env python3
"""Checks the schemas are valid JSON Schema, and every example file matches its schema.
Example files are named after their schema: examples/*/criteria.json -> schemas/criteria.schema.json"""
import json, sys
from pathlib import Path
from jsonschema import Draft202012Validator

root = Path(__file__).parent
failed = False
schemas = {}
for path in sorted((root / "schemas").glob("*.schema.json")):
    schema = json.loads(path.read_text())
    Draft202012Validator.check_schema(schema)
    schemas[path.name.removesuffix(".schema.json")] = schema
    print(f"schema ok   {path.relative_to(root)}")
for path in sorted((root / "examples").rglob("*.json")):
    schema = schemas.get(path.stem)
    if schema is None:
        print(f"NO SCHEMA   {path.relative_to(root)}"); failed = True; continue
    errors = list(Draft202012Validator(schema).iter_errors(json.loads(path.read_text())))
    for e in errors:
        print(f"INVALID     {path.relative_to(root)}: {'/'.join(map(str, e.path))}: {e.message}")
    failed |= bool(errors)
    if not errors:
        print(f"example ok  {path.relative_to(root)}")
sys.exit(1 if failed else 0)

# Project recipes, imported by the template's justfile.

# Fail if the example's session snapshot, which the molab badge reads, is stale
[group('check')]
check-snapshot:
  # An up-to-date snapshot is skipped, so a diff means it was stale. `-` because the example raises on purpose.
  -marimo export session --no-sandbox examples/notebook.py
  git diff --exit-code examples/__marimo__/session/

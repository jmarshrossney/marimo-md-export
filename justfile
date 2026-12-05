_:
  @just lint typecheck test docs

# Format and lint the package using ruff, and lint the examples using marimo.
lint:
  ruff format
  ruff check --fix
  marimo check examples/notebook.py

# Same as `lint`, but doesn't make any formatting changes.
lint-check:
  ruff format --check
  ruff check
  marimo check examples/notebook.py

# Run the test suite using pytest.
test:
  pytest

# Run tests with coverage report (requires pytest-cov).
test-cov:
  pytest --cov=marimo_md_export --cov-report=term-missing --cov-fail-under=90

# Run static type checker.
typecheck:
  pyright

# Build the documentation using Zensical.
docs:
  # Also rewrites the example's session snapshot: commit that only with a change to the notebook.
  # Writes docs/example.md, the path the notebook declares in its script block.
  marimo-md-export examples/notebook.py
  # --clean or else cli changes won't trigger a rebuild
  zensical build --clean

# Fail if the example's session snapshot, which the molab badge reads, is stale.
check-snapshot:
  # An up-to-date snapshot is skipped, so a diff means it was stale. `-` because the example raises on purpose.
  -marimo export session --no-sandbox examples/notebook.py
  git diff --exit-code examples/__marimo__/session/

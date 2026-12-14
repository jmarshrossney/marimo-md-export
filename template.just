# Maintained by jmarshrossney/python-package-template: `copier update` merges
# template changes into this file, and local edits here will conflict.
# The project's recipes go in `justfile`, which imports this file: one with
# the name of a recipe here replaces it.

set allow-duplicate-recipes
set positional-arguments
set script-interpreter := ["bash", "-euo", "pipefail"]

# The quick check suite. `[default]`, or the justfile's first recipe would be.
[default]
_: lint typecheck test docs

# `marimo check --fix` can strand an import, so it runs before `ruff check --fix`
# removes it. It is given only the notebooks: it fails on any other `.py` file.
# A notebook's `[tool.uv.sources]` entry for a package the project also sources
# is copied from the project's, or the two conflict when the notebook runs.
[doc('Format and lint, fixing what can be fixed')]
[group('check')]
[script]
lint:
  nbs=$(uv run --quiet --script dev/notebooks.py paths)
  uv run --quiet --script dev/notebooks.py sources write
  ruff format
  [[ -z $nbs ]] || marimo check --fix $nbs
  ruff check --fix
  [[ -z $nbs ]] || marimo check --strict $nbs

# Lint without changing files (for CI)
[group('check')]
[script]
lint-check:
  nbs=$(uv run --quiet --script dev/notebooks.py paths)
  uv run --quiet --script dev/notebooks.py sources check
  ruff format --check
  ruff check
  [[ -z $nbs ]] || marimo check --strict $nbs

# `marimo check` fixes non-canonical cell signatures silently, so only the diff
# catches them.
[doc('Check notebooks are in canonical form')]
[group('notebooks')]
[script]
lint-notebooks:
  nbs=$(uv run --quiet --script dev/notebooks.py paths)
  [[ -n $nbs ]] || exit 0
  marimo check --fix $nbs
  git diff --exit-code -- $nbs

# Type-check with pyright
[group('check')]
typecheck:
  pyright

# Run the tests
[group('test')]
test:
  pytest

# Run the tests with coverage
[group('test')]
test-cov:
  pytest --cov=marimo_md_export --cov-report=term-missing --cov-fail-under=90

# Run the examples in docstrings
[group('test')]
doctest:
  pytest --doctest-modules src/marimo_md_export

# Open a notebook in marimo
[group('notebooks')]
[arg('path', pattern='\S+\.py')]
edit-notebook path:
  uv run --quiet --script dev/notebooks.py edit "$1"

# Run a notebook as a script
[group('notebooks')]
[arg('path', pattern='\S+\.py')]
run-notebook path:
  uv run --quiet --script dev/notebooks.py script "$1"

# Create a notebook
[group('notebooks')]
[arg('path', pattern='\S+\.py')]
new-notebook path:
  uv run --quiet --script dev/notebooks.py new "$1" --release pypi --repo jmarshrossney/marimo-md-export --docs

# `--clean`: zensical's cache does not see a change to a file included with
# `pymdownx.snippets`, so a regenerated snippet would be ignored.
[doc('Build the docs, without re-exporting notebooks')]
[group('docs')]
docs: pre-docs
  zensical build --clean

# Runs before `docs`: redefine it in the justfile to generate what the docs
# include.
[private]
pre-docs:

# Export notebooks into the docs, or all with a page if none given
[group('docs')]
[arg('paths', pattern='\S+\.py')]
docs-notebooks *paths:
  uv run --quiet --script dev/notebooks.py export "$@"

# `zensical serve` has no `--clean`, so it can miss a regenerated snippet.
[doc('Serve the docs, without re-exporting notebooks')]
[group('docs')]
docs-serve:
  zensical serve

# Update pinned tool versions and relock
[group('maintain')]
[script]
bump:
  v=$(uv self version --short)
  IFS=. read -r major minor _ <<< "$v"
  floor="$major.$minor.0"
  cap="$major.$((minor + 1)).0"
  pre-commit autoupdate \
    --repo https://github.com/astral-sh/ruff-pre-commit \
    --repo https://github.com/RobertCraigie/pyright-python \
    --repo https://github.com/jmarshrossney/desphinx
  sed -i.bak -E "/astral-sh\/uv-pre-commit/,/rev:/ s/(rev:[[:space:]]*)v?[0-9.]+/\1$v/" \
    .pre-commit-config.yaml
  sed -i.bak -E "s/uv_build>=[0-9.]+,<[0-9.]+/uv_build>=$floor,<$cap/" pyproject.toml
  rm .pre-commit-config.yaml.bak pyproject.toml.bak
  grep -q "rev: $v$" .pre-commit-config.yaml \
    || { echo "uv-pre-commit rev not rewritten in .pre-commit-config.yaml" >&2; exit 1; }
  grep -q "uv_build>=$floor,<$cap" pyproject.toml \
    || { echo "uv_build requirement not rewritten in pyproject.toml" >&2; exit 1; }
  uv lock
  # A uv inside the range builds with its own backend and skips resolving
  # uv_build; forcing PEP 517 checks what other frontends and uv versions see.
  out=$(mktemp -d)
  trap 'rm -rf "$out"' EXIT
  uv build --force-pep517 --wheel --out-dir "$out" >/dev/null \
    || { echo "uv_build>=$floor is not installable; it may be newer than the exclude-newer cutoff" >&2; exit 1; }
  git --no-pager diff --stat

# Each pull request's description carries one line for CHANGELOG.md, which CI
# checks and which no pull request may write itself.
[doc("Add merged pull requests' changelog lines to CHANGELOG.md, under the version")]
[group('release')]
changelog version="":
  uv run --quiet --script dev/changelog.py add --version "${1:-$(uv version --short)}"

# Tag and publish a release
[group('release')]
[script]
release: _on-pushed-main pre-release
  v=$(uv version --short)
  [[ $v != *dev* ]] || { echo "refusing to release dev version $v" >&2; exit 1; }
  stale=$(uv run --quiet --script dev/notebooks.py pins check "$v" --release pypi --repo jmarshrossney/marimo-md-export)
  [[ -z $stale ]] || { echo "notebooks not pinned to a floor at $v (run \`just pin-notebooks\` and commit):" $stale >&2; exit 1; }
  just check-release-deps
  # A pre-release's notes are the section of the version it leads to.
  git ls-files --error-unmatch CHANGELOG.md >/dev/null 2>&1 \
    || { echo "CHANGELOG.md is not committed: run \`just changelog $v\` on main and commit it" >&2; exit 1; }
  notes=$(mktemp)
  trap 'rm -f "$notes"' EXIT
  uv run --quiet --script dev/changelog.py notes "$v" > "$notes"
  pre=
  [[ ! $v =~ (a|b|rc)[0-9]+$ ]] || pre=--prerelease
  git tag -a "v$v" -m "v$v"
  git push origin "v$v"
  gh release create "v$v" --verify-tag --notes-file "$notes" $pre

# Runs before `release` tags: redefine it in the justfile to add a check.
[private]
pre-release:

# Releases publish origin/main, so the local tree must match it.
[private]
[script]
_on-pushed-main:
  [[ $(git branch --show-current) == main ]] || { echo "not on main" >&2; exit 1; }
  git diff --quiet HEAD || { echo "uncommitted changes" >&2; exit 1; }
  git fetch --quiet origin main
  [[ $(git rev-parse HEAD) == $(git rev-parse origin/main) ]] \
    || { echo "main differs from origin/main" >&2; exit 1; }
  gh auth status >/dev/null || { echo "gh is not logged in" >&2; exit 1; }

# Checks the runtime dependencies and extras of the version in pyproject.toml;
# dependency groups are not checked, since users never install them.
# A stable version cannot allow a pre-release.
# The wheel omits `[tool.uv.sources]` and names each dependency bare, which pip
# looks for on PyPI, so no runtime dependency can have a git, url or path source.
[doc('Refuse runtime dependencies this release cannot name')]
[group('release')]
check-release-deps:
  #!/usr/bin/env -S uv run --quiet --no-project --with packaging python
  import re
  import subprocess
  import sys
  import tomllib
  from functools import cache

  from packaging.requirements import Requirement
  from packaging.utils import canonicalize_name
  from packaging.version import InvalidVersion, Version

  pyproject = tomllib.load(open("pyproject.toml", "rb"))
  project = pyproject["project"]
  stable = not Version(project["version"]).is_prerelease
  deps = project.get("dependencies", [])
  for extra in project.get("optional-dependencies", {}).values():
      deps += extra

  errors = []
  if stable:
      errors += [
          f"  {d}: allows a pre-release"
          for d in deps
          if Requirement(d).specifier.prereleases
      ]

  names = {canonicalize_name(Requirement(d).name) for d in deps}
  sources = pyproject.get("tool", {}).get("uv", {}).get("sources", {})
  for name, entries in sources.items():
      if canonicalize_name(name) not in names:
          continue
      for source in entries if isinstance(entries, list) else [entries]:
          kind = next((k for k in ("git", "url", "path") if k in source), None)
          if kind:
              errors.append(f"  {name}: {kind} source, which the wheel omits")

  if errors:
      errors = dict.fromkeys(errors)
      sys.exit(f"v{project['version']} cannot depend on these:\n" + "\n".join(errors))

# Raise notebooks' floor on this package to this version
[group('release')]
pin-notebooks:
  @uv run --quiet --script dev/notebooks.py pins write "$(uv version --short)" --release pypi --repo jmarshrossney/marimo-md-export
  @git --no-pager diff --stat

# Dry-run publishing to TestPyPI
[group('release')]
[script]
release-test: _on-pushed-main
  v=$(uv version --short)
  ! curl -sf "https://test.pypi.org/pypi/marimo-md-export/$v/json" >/dev/null \
    || { echo "$v is already on TestPyPI" >&2; exit 1; }
  gh workflow run publish.yml -f target=testpypi
  echo "triggered TestPyPI publish of $v; follow it with: gh run watch"

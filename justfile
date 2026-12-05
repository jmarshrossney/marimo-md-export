set positional-arguments
set script-interpreter := ["bash", "-euo", "pipefail"]

# The quick check suite.
_: lint typecheck test check-notebooks docs

# `marimo check --fix` can strand an import, so it runs before `ruff check --fix`
# removes it. It is given only the notebooks: it fails on any other `.py` file.
[doc('Format and lint, fixing what can be fixed')]
[group('check')]
[script]
lint:
  nbs=$(uv run --quiet --script dev/notebooks.py paths)
  ruff format
  [[ -z $nbs ]] || marimo check --fix $nbs
  ruff check --fix
  [[ -z $nbs ]] || marimo check --strict $nbs

# Lint without changing files (for CI)
[group('check')]
[script]
lint-check:
  nbs=$(uv run --quiet --script dev/notebooks.py paths)
  ruff format --check
  ruff check
  [[ -z $nbs ]] || marimo check --strict $nbs

# `marimo check` fixes non-canonical cell signatures silently, so only the diff
# catches them.
[doc('Check notebooks are in canonical form')]
[group('check')]
[script]
check-canonical:
  nbs=$(uv run --quiet --script dev/notebooks.py paths)
  [[ -n $nbs ]] || exit 0
  marimo check --fix $nbs
  git diff --exit-code -- $nbs

[doc('Run notebooks, or all if none given')]
[group('check')]
[arg('paths', pattern='\S+\.py')]
check-notebooks *paths:
  uv run --quiet --script dev/notebooks.py check "$@"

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
edit path:
  uv run --quiet --script dev/notebooks.py edit "$1"

# Create a notebook
[group('notebooks')]
[arg('path', pattern='\S+\.py')]
new-notebook path:
  uv run --quiet --script dev/notebooks.py new "$1" --release pypi --repo jmarshrossney/marimo-md-export --docs

# Build the docs, without re-exporting notebooks
[group('docs')]
docs:
  zensical build

# Export notebooks into the docs, or all if none given
[group('docs')]
[arg('paths', pattern='\S+\.py')]
docs-notebooks *paths:
  uv run --quiet --script dev/notebooks.py export "$@"

# Serve the docs, without re-exporting notebooks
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
  uv build --force-pep517 --wheel --out-dir "$(mktemp -d)" >/dev/null \
    || { echo "uv_build>=$floor is not installable; it may be newer than the exclude-newer cutoff" >&2; exit 1; }
  git --no-pager diff --stat

# Tag and publish a release
[group('release')]
[script]
release: _on-pushed-main
  v=$(uv version --short)
  [[ $v != *dev* ]] || { echo "refusing to release dev version $v" >&2; exit 1; }
  if [[ $v =~ (a|b|rc)[0-9]+$ ]]; then
    pre=--prerelease
  else
    pre=
    just check-release-deps
  fi
  git tag -a "v$v" -m "v$v"
  git push origin "v$v"
  gh release create "v$v" --verify-tag --generate-notes $pre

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

# Dependency groups are not checked: users never install them.
[doc('Refuse pre-release runtime dependencies')]
[group('release')]
check-release-deps:
  #!/usr/bin/env -S uv run --quiet --no-project --with packaging python
  import sys
  import tomllib

  from packaging.requirements import Requirement

  project = tomllib.load(open("pyproject.toml", "rb"))["project"]
  deps = project.get("dependencies", [])
  for extra in project.get("optional-dependencies", {}).values():
      deps += extra

  pre = [d for d in deps if Requirement(d).specifier.prereleases]
  if pre:
      sys.exit(
          "a stable release cannot depend on pre-releases:\n"
          + "\n".join(f"  {d}" for d in pre)
      )

# Dry-run publishing to TestPyPI
[group('release')]
[script]
release-test: _on-pushed-main
  v=$(uv version --short)
  ! curl -sf "https://test.pypi.org/pypi/marimo-md-export/$v/json" >/dev/null \
    || { echo "$v is already on TestPyPI" >&2; exit 1; }
  gh workflow run publish.yml -f target=testpypi
  echo "triggered TestPyPI publish of $v; follow it with: gh run watch"

# Project-specific recipes go here: the template never writes this file, so
# `copier update` cannot conflict with them. They cannot override these.
import? 'marimo-md-export.just'

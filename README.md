# marimo-md-export

[![PyPI version](https://img.shields.io/pypi/v/marimo-md-export)](https://pypi.org/project/marimo-md-export/)
[![Python versions](https://img.shields.io/pypi/pyversions/marimo-md-export)](https://pypi.org/project/marimo-md-export/)
[![License](https://img.shields.io/pypi/l/marimo-md-export)](https://github.com/jmarshrossney/marimo-md-export/blob/main/LICENSE)
[![CI](https://github.com/jmarshrossney/marimo-md-export/actions/workflows/ci.yml/badge.svg)](https://github.com/jmarshrossney/marimo-md-export/actions/workflows/ci.yml)
[![Docs](https://github.com/jmarshrossney/marimo-md-export/actions/workflows/docs.yml/badge.svg)](https://jmarshrossney.github.io/marimo-md-export)

A CLI tool that wraps `marimo export`, extracts rendered outputs from the HTML export, and injects them into the markdown export.
The result is a markdown document with tables (as GFM or HTML), console output, and other cell outputs, plus a sidecar assets directory for figures and the intermediate HTML notebook.

**[Full documentation](https://jmarshrossney.github.io/marimo-md-export)**

## Quick start

Write your marimo `.py` notebook — cell outputs are rendered by default:

```python
fig, ax = plt.subplots()
ax.plot(x, np.sin(x))
fig
```

Then run:

```sh
uvx marimo-md-export notebook.py output.md
```

This writes `output.md`, plus `output_assets/notebook.html` and `output_assets/figure-1.png` (and so on).

## Integrating with documentation sites

`marimo-md-export` is designed to produce markdown pages for static site generators like [mkdocs](https://www.mkdocs.org/) or [zensical](https://zensical.org/).
Both work identically for this purpose.

**1. Add as a docs dependency:**

```sh
uv add --group docs marimo-md-export
```

**2. Add a build step** that converts your notebook(s) before building the site.

For example, as a [just](https://github.com/casey/just) recipe:

```just
docs:
  marimo-md-export examples/notebook.py
  zensical build
```

This runs `marimo-md-export` to produce a markdown page (with cell outputs injected) at `docs/example.md` (in this case, the output path is declared in the script's metadata block), then builds the site.

## Developer setup

Install the project and its development dependencies with

```sh
uv sync
```

A [`justfile`](justfile) provides the common tasks.

```sh
just     # runs everything
just -l  # list commands
```

Prefix with `uv run` (or use something like `direnv` to automatically activate the environment).

Install [`pre-commit`](https://pre-commit.com/) so that the hooks in [`.pre-commit-config.yaml`](.pre-commit-config.yaml) run before each commit:

```sh
uv tool install pre-commit
pre-commit install
```

## Contributing

Welcome, with some caveats and a few small requests. Please read [CONTRIBUTING.md](CONTRIBUTING.md). Thanks!

# User guide

`marimo-md-export` runs your notebook and writes a markdown page with its outputs, ready for a docs site.
The notebook's dependencies must be available where it runs.
The simplest way is to declare them in the notebook's [script block](https://docs.astral.sh/uv/guides/integration/marimo/#using-marimo-with-inline-script-metadata) (including your own package if the notebook imports it) and pass `--sandbox`.

## Quickstart

Prerequisites:

1. [uv installed](https://docs.astral.sh/uv/getting-started/installation/)

2. A [marimo](https://marimo.io/) notebook in the `.py` format[^1] with dependencies declared in its [PEP 723 metadata block](https://peps.python.org/pep-0723/)

Take a look at the [example notebook](https://github.com/jmarshrossney/marimo-md-export/blob/main/examples/notebook.py).

```sh
uvx marimo-md-export notebook.py output.md --sandbox
```

[^1]: Using `.py` format as the notebook source means you can take advantage of Python tooling (linters, type checkers etc.) and `python notebook.py` just works.

This writes `output.md` with rendered cell outputs, and an `output_assets/` directory containing the HTML notebook plus any figures:

```text
output.md
output_assets/notebook.html
output_assets/figure-1.png
output_assets/figure-2.svg
…
```

Existing files are overwritten by default.

`--sandbox` runs the notebook in an environment built from its script block, so its dependencies don't need installing alongside `marimo-md-export`.
If it fails with `ModuleNotFoundError`, see [Troubleshooting](troubleshooting.md#a-cell-fails-with-modulenotfounderror).

There are several optional arguments: run `marimo-md-export --help`, or see the [Reference](reference.md#marimo-md-export), for all available options.
The output path and other options can also be set in the notebook's script block (see [Script block options](reference.md#script-block-options)).

### Installing as a stand-alone tool

=== "uv"

    ```sh
    uv tool install marimo-md-export
    ```

=== "pip"

    ```sh
    pipx install marimo-md-export
    ```

The `marimo-md-export` command is then available globally on your system, and can be run without `uvx`.

## Integrating with documentation sites

`marimo-md-export` is designed to produce markdown pages for static site generators like [mkdocs](https://www.mkdocs.org/) or [zensical](https://zensical.org/).

My suggestion is to add an extra build step that converts your notebook(s) before building the site (and to gitignore the outputs).

For example, as a [just](https://github.com/casey/just) recipe:

```just
docs:
  uvx marimo-md-export@0.11.0 notebook.py docs/notebook.md --sandbox
  zensical build
```

This runs `marimo-md-export` to produce a markdown page (with cell outputs injected) at `docs/notebook.md`, then builds the site.
Pinning the version keeps the build from changing under you.

## Controlling the output

Comments in a cell's code, and marimo's own `hide_code`, control how that cell appears in the export.
Markers stay in the code shown on the page.

### Hide code

`marimo-md-export` respects `hide_code`: a cell decorated with `@app.cell(hide_code=True)` (which the marimo editor does when you hide a cell's code) will be omitted from the export, while its outputs are still rendered.

```python
@app.cell(hide_code=True)
def _(mo):
    mo.md("Only this text appears on the page.")
```

### Hide output

Cell outputs are rendered in the export by default.
If a cell produces output you don't want in the export, add `# @suppress` anywhere inside the cell.
The cell's code block still appears in the markdown.

```python
@app.cell
def _(df):
    # @suppress
    print(df.describe())
```

### Cells that raise

By default, a cell that raises an exception fails the export: the command exits 1 and writes nothing.

To show error output on purpose, mark the cell that raises with `# @raises`, optionally naming the exception:

```python
@app.cell
def _():
    # @raises ValueError
    raise ValueError("bad input")
```

The traceback is then rendered as the cell's output.
The marker is strict: the export also fails if a marked cell does not raise, or raises a different exception than the one named.
Cells that depend on one that raised report an error of their own, so they fail the export unless marked too.

### Long lines

Long lines in console and other plain-text output wrap by default.
Pass `--overflow scroll` to make them scroll horizontally instead.
Add `# @scroll` or `# @wrap` to a cell to override this for that cell's output.

```python
@app.cell
def _(results):
    # @scroll
    print(results.to_string())
```

## Plotly figures

Plotly figures can be rasterised to PNG during export, but this requires installing with the `plotly` extra:

```sh
uvx --from "marimo-md-export[plotly]" marimo-md-export notebook.py output.md --sandbox
```

This is done through [kaleido](https://github.com/plotly/Kaleido) and needs a Chromium-based browser (Chrome, Chromium, Edge, Brave, Vivaldi) to be installed.
If figures appear as placeholder comments, see [Troubleshooting](troubleshooting.md#plotly-figures-appear-as-placeholder-comments).

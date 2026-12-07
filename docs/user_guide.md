# User guide

## Installation

### One-off use

To run without installing:

```sh
uvx marimo-md-export notebook.py output.md --sandbox
```

The notebook must declare its own dependencies inline, so that it runs as a stand-alone script (see [using marimo with inline script metadata](https://docs.astral.sh/uv/guides/integration/marimo/#using-marimo-with-inline-script-metadata)).
See [Python environments](#python-environments) for what `--sandbox` does, and the alternatives.

### As a stand-alone tool

=== "uv"

    ```sh
    uv tool install marimo-md-export
    ```

=== "pip"

    ```sh
    pipx install marimo-md-export
    ```

The `marimo-md-export` command is then available globally on your system.

### As a project dependency

Install and add to your `pyproject.toml`:

=== "uv"

    ```sh
    uv add marimo-md-export
    ```

=== "pip"

    ```sh
    pip install marimo-md-export
    ```

    Then manually add `marimo-md-export` to `pyproject.toml`.

### `plotly` extra

Plotly figures can be rasterised to PNG during export, but this requires installing with the `plotly` extra:

=== "uv"

    ```sh
    uv tool install "marimo-md-export[plotly]"  # stand-alone
    uv add "marimo-md-export[plotly]"           # project dependency
    ```

=== "pip"

    ```sh
    pipx install "marimo-md-export[plotly]"  # stand-alone
    pip install "marimo-md-export[plotly]"   # project dependency
    ```

This is done through [kaleido](https://github.com/plotly/Kaleido) and needs a Chromium-based browser (Chrome, Chromium, Edge, Brave, Vivaldi) to be installed.

## Python environments

`marimo-md-export` runs the notebook, so the notebook's dependencies must be installed wherever it runs.
There are two options.

### marimo-md-export's environment

By default, the notebook runs in the same environment as `marimo-md-export`.
If `marimo-md-export` is a project dependency, that is the project's environment, so the notebook can import anything the project installs, including the project itself:

=== "uv"

    ```sh
    uv run marimo-md-export notebook.py output.md
    ```

=== "pip"

    ```sh
    source .venv/bin/activate
    marimo-md-export notebook.py output.md
    ```

With `uvx`, add the notebook's dependencies with `--with`:

```sh
uvx --with numpy --with pandas marimo-md-export notebook.py output.md
```

### A sandbox

With `--sandbox`, the notebook runs in an environment built from its [script block](https://docs.astral.sh/uv/guides/integration/marimo/#using-marimo-with-inline-script-metadata) instead:

```python
# /// script
# dependencies = ["marimo", "numpy", "pandas"]
# ///
```

```sh
uvx marimo-md-export notebook.py output.md --sandbox
```

This keeps the notebook self-contained: the same script block serves `marimo edit --sandbox`.
It needs [uv](https://docs.astral.sh/uv/) installed, and the notebook cannot import your project's own package unless the script block declares it.

### Plotly figures

`plotly` must be installed wherever the notebook runs, but `kaleido` (the `plotly` extra) must be installed alongside `marimo-md-export`, because figures are rasterised after the notebook has run.
With `--sandbox`, that means `plotly` in the script block and the extra on `marimo-md-export`:

```sh
uvx --from "marimo-md-export[plotly]" marimo-md-export notebook.py output.md --sandbox
```

If a cell fails with `ModuleNotFoundError`, the export stops and suggests these options.

## Usage

### Write your notebook

This tool requires marimo notebooks in `.py` format (not `.md`).[^1]

[^1]: Using `.py` format as the notebook source means you can take advantage of Python tooling (linters, type checkers etc.) and `python notebook.py` just works.

Take a look at the [example notebook](https://github.com/jmarshrossney/marimo-md-export/blob/main/examples/notebook.py), or see the [Marimo docs](https://docs.marimo.io/) for guidance.

### Run the export

`marimo-md-export` requires, at minimum, the `.py` marimo notebook and the output path for the `.md` export.

```sh
marimo-md-export notebook.py output.md
```

!!! warning "Existing files are overwritten by default."

    To ensure fully non-interactive operation, `--force` is always passed to `marimo export`, suppressing file-overwrite prompts.

There are several optional arguments: run `marimo-md-export --help`, or see the [Reference](reference.md#marimo-md-export), for all available options.
The output path and most options can also be set in the notebook's script block (see [Script block options](reference.md#script-block-options)).

## Integrating with documentation sites

`marimo-md-export` is designed to produce markdown pages for static site generators like [mkdocs](https://www.mkdocs.org/) or [zensical](https://zensical.org/).

My suggestion is to add an extra build step that converts your notebook(s) before building the site (and to gitignore the outputs).

For example, this project uses the following [just](https://github.com/casey/just) recipe:

```just
docs:
  marimo-md-export examples/notebook.py
  zensical build
```

This runs `marimo-md-export` to produce a markdown page (with cell outputs injected) at `docs/example.md` (in this case, the output path is declared in the script's [metadata block](reference.md#script-block-options)), then builds the site.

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

## Assets directory

By default, any auxiliary files are written under `{output_stem}_assets/` beside the markdown file.
This includes the output of `marimo export html` (given `--keep-html`, the default) and any images (given `--no-self-contained`, the default).

For `docs/example.md` that means:

```text
docs/example.md
docs/example_assets/notebook.html
docs/example_assets/figure-1.png
docs/example_assets/figure-2.svg
…
```


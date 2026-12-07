# User guide

## Installation

### As a stand-alone tool

=== "uv"

    ```sh
    uv tool install marimo-md-export
    ```

=== "pipx"

    ```sh
    pipx install marimo-md-export
    ```

The `marimo-md-export` command is then available globally on your system.

To run without installing:

```sh
uvx marimo-md-export notebook.py output.md
```

TODO: this needs a pipx / python equivalent and tab panel! And the tab panels should be linked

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

Plotly figures can be rasterised to PNG during export, but this requires installing with the `plotly` extra

```sh
uv add "marimo-md-export[plotly]"
```

TODO: tab panel with pip install isntructions too

This is done through [kaleido](https://github.com/plotly/Kaleido) and needs a Chromium-based browser (Chrome, Chromium, Edge, Brave, Vivaldi) to be installed.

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


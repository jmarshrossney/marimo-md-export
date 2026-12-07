# User guide

`marimo-md-export` requires notebooks to be in `.py` format.[^1]
Take a look at the [example notebook](https://github.com/jmarshrossney/marimo-md-export/blob/main/examples/notebook.py) or the [marimo docs](https://marimo.io/) to familiarise yourself with the structure and syntax.

[^1]: Using `.py` format as the notebook source means you can take advantage of Python tooling (linters, type checkers etc.) and `python notebook.py` just works.

`marimo-md-export` runs your notebook, so the notebook's dependencies must be installed wherever it runs.
There are two ways to set this up:

- If your notebooks use your project's environment, where you have installed your project's dependencies (and probably your own package), start with [Notebooks in a project](#notebooks-in-a-project).
- If each notebook declares its own dependencies in a script block, see [Stand-alone notebooks](#stand-alone-notebooks), which builds on the first section.

## Notebooks in a project

### Installation

Install `marimo-md-export` into your project's environment (alongside the notebook's dependencies)

=== "uv"

    ```sh
    uv add marimo-md-export
    ```

=== "pip"

    ```sh
    pip install marimo-md-export
    ```

    Then manually add `marimo-md-export` to `pyproject.toml`.

Or, to convert notebooks locally without adding a dependency to each project, install it once as a stand-alone tool:

=== "uv"

    ```sh
    uv tool install marimo-md-export
    ```

=== "pip"

    ```sh
    pipx install marimo-md-export
    ```

The `marimo-md-export` command is then available globally on your system.

Either way, the notebook runs with the first `marimo` on your `PATH`, so `marimo` and the notebook's dependencies must be installed in the project, and the project's environment must be in use when you run it, as below.

If your notebook contains [plotly](https://plotly.com/python/) figures, replace `marimo-md-export` with `"marimo-md-export[plotly]"` in the above commands (see [Optional extras](#optional-extras)).

### Usage

Assuming `notebook.py` is a marimo notebook in the working directory, run

=== "uv"

    ```sh
    uv run marimo-md-export notebook.py output.md
    ```

=== "pip"

    ```sh
    source .venv/bin/activate
    marimo-md-export notebook.py output.md
    ```

This writes `output.md` with rendered cell outputs, and an `output_assets/` directory containing the HTML notebook plus any figures:

```text
output.md
output_assets/notebook.html
output_assets/figure-1.png
output_assets/figure-2.svg
…
```

Existing files are overwritten by default.

There are several optional arguments: run `marimo-md-export --help`, or see the [Reference](reference.md#marimo-md-export), for all available options.
The output path and other options can also be set in the notebook's script block (see [Script block options](reference.md#script-block-options)).

## Stand-alone notebooks

In the example above, the notebook's dependencies are installed in the same Python environment as `marimo-md-export` (the main project environment).

However, following [PEP 723](https://peps.python.org/pep-0723/), notebooks can instead declare their own dependencies in the [script block](https://docs.astral.sh/uv/guides/integration/marimo/#using-marimo-with-inline-script-metadata), e.g.

```python
# /// script
# dependencies = ["marimo", "numpy", "pandas"]
# ///
```

This keeps notebooks self-contained and portable; they can be run in a dedicated environment built from their script block with `uv run` or, in the case of marimo notebooks, `marimo run --sandbox` (see the [marimo docs](https://docs.marimo.io/guides/package_management/sandboxes/)).

To convert stand-alone notebooks, pass the `--sandbox` flag to `marimo-md-export`,

```sh
marimo-md-export notebook.py output.md --sandbox
```

### Running with uvx

With `--sandbox`, `marimo-md-export` does not need to be installed in any particular environment: a project dependency or a stand-alone tool both work, and so does running it with `uvx` without installing it at all:

```sh
uvx marimo-md-export notebook.py output.md --sandbox
```

### Specifying the documented package in script metadata

The notebook cannot import your project's own package unless the script block declares it, and then it imports the package as the script block declares it.
That is usually the published version, not your working tree, and the export fails before the first release, or before a pinned tag is pushed.
To render the working tree, use the project's environment as in [Notebooks in a project](#notebooks-in-a-project), or see [Stand-alone notebooks that document your package](#stand-alone-notebooks-that-document-your-package) for a way to keep the script block and still build against the working tree.

## Integrating with documentation sites

`marimo-md-export` is designed to produce markdown pages for static site generators like [mkdocs](https://www.mkdocs.org/) or [zensical](https://zensical.org/).

My suggestion is to add an extra build step that converts your notebook(s) before building the site (and to gitignore the outputs).

### Building locally

Add `marimo-md-export` to a docs dependency group, so the lockfile pins its version and the build doesn't change under you:

```sh
uv add --group docs marimo-md-export
```

Then, for example, as a [just](https://github.com/casey/just) recipe:

```just
docs:
  uv run marimo-md-export notebook.py docs/notebook.md
  zensical build
```

This runs `marimo-md-export` to produce a markdown page (with cell outputs injected) at `docs/notebook.md`, then builds the site.
The notebook imports your working tree, so the page matches the code you are documenting.

### Building in CI

The same recipe runs in CI after installing the docs group:

```sh
uv sync --group docs --locked
uv run just docs
```

The rest of the site is built from the checked-out code, so the notebook should be too: a page that imported a different version of your package could disagree with the pages around it.
If the site should document the latest release rather than unreleased work on `main`, deploy it when a release is published, so the checkout is the release tag.
Builds on pull requests can still run without deploying, so broken docs fail before merge.

#### Stand-alone notebooks that document your package

Neither setup above fits a stand-alone notebook that imports your own package.
Its script block names your package as a reader would install it, usually the published version, so `--sandbox` would render that instead of the checkout, while the project's environment would ignore the script block altogether.

Instead, run `marimo-md-export` in an isolated environment that installs the working tree in place of your package, plus the script block's other dependencies:

```sh
uv run --isolated --no-project --with-editable . --with numpy --with pandas \
  --with marimo-md-export marimo-md-export notebook.py docs/notebook.md
```

[python-package-template](https://github.com/jmarshrossney/python-package-template) does this for every notebook, reading each script block, and deploys its docs on release.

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

## Optional extras

Some outputs need extra packages to export.
These are installed as extras of `marimo-md-export`, such as `"marimo-md-export[plotly]"`, in place of `marimo-md-export` in any of the install commands above.
The extra must be installed alongside `marimo-md-export`, because it is used after the notebook has run, while the library the notebook uses must be installed wherever the notebook runs: the project's environment, or the script block with `--sandbox`.

### Plotly figures

Plotly figures can be rasterised to PNG during export, but this requires installing with the `plotly` extra, which installs [kaleido](https://github.com/plotly/Kaleido).
`plotly` itself must be installed wherever the notebook runs.
With `--sandbox`, that means `plotly` in the script block and the extra on `marimo-md-export`, for example:

```sh
uvx --from "marimo-md-export[plotly]" marimo-md-export notebook.py output.md --sandbox
```

kaleido needs a Chromium-based browser (Chrome, Chromium, Edge, Brave, Vivaldi) to be installed.
If figures appear as placeholder comments, see [Troubleshooting](troubleshooting.md#plotly-figures-appear-as-placeholder-comments).

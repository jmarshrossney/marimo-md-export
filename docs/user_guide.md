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

Install `marimo-md-export` into your project's environment (alongside the notebook's dependencies) as a development dependency, so it is not installed with your package:

=== "uv"

    ```sh
    uv add --dev marimo-md-export
    ```

=== "pip"

    ```sh
    pip install marimo-md-export
    ```

    Then manually add `marimo-md-export` to a dependency group in `pyproject.toml`.

Alternatively, if you prefer to install tools globally rather than on a per-project basis, you can do so:

=== "uv"

    ```sh
    uv tool install marimo-md-export
    ```

=== "pip"

    ```sh
    pipx install marimo-md-export
    ```

The project's environment must still have `marimo` installed, since that is where the notebook runs.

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
Following [PEP 723](https://peps.python.org/pep-0723/), notebooks can instead declare their own dependencies in the [script block](https://docs.astral.sh/uv/guides/integration/marimo/#using-marimo-with-inline-script-metadata), e.g.

```python
# /// script
# dependencies = ["marimo", "numpy", "pandas"]
# ///
```

This keeps notebooks self-contained and portable; they can be run in a dedicated environment built from their script block (see the [uv docs](https://docs.astral.sh/uv/guides/scripts/#declaring-script-dependencies) or [marimo docs](https://docs.marimo.io/guides/package_management/sandboxes/) for more on this).

To convert stand-alone notebooks, pass the `--sandbox` flag to `marimo-md-export`:

```sh
marimo-md-export notebook.py output.md --sandbox
```

### Running with uvx

With `--sandbox`, `marimo-md-export` does not need to be installed in any particular environment: a project dependency or a stand-alone tool both work, and so does running it with `uvx` without installing it at all:

```sh
uvx marimo-md-export notebook.py output.md --sandbox
```

### Importing your own package

The notebook cannot import your project's own package unless the script block declares it.
There are two ways to declare it, with different trade-offs.

A path source installs your package from your working tree, so the page shows the code you are working on:

```python
# /// script
# dependencies = ["marimo", "mypackage"]
#
# [tool.uv.sources]
# mypackage = { path = "../", editable = true }
# ///
```

The path is resolved relative to the notebook's directory, so this example is for a notebook one level below the project root.
The notebook then only runs inside your checkout: anyone who downloads it on its own cannot install your package from that path.

Declaring the published package keeps the notebook portable, but the page shows the released version rather than your working tree, and the export fails before the first release:

```python
# /// script
# dependencies = ["marimo", "mypackage>=1.2"]
# ///
```

To get both, see [Stand-alone notebooks in the docs](#stand-alone-notebooks-in-the-docs).

## Integrating with documentation sites

`marimo-md-export` is designed to produce markdown pages for static site generators like [mkdocs](https://www.mkdocs.org/) or [zensical](https://zensical.org/).

My suggestion is to add an extra build step that converts your notebook(s) before building the site, and to gitignore the outputs.

### Building locally

Install `marimo-md-export` as a development dependency, as in [Installation](#installation), so the lockfile pins its version and the build doesn't change under you.
If you keep docs tools in their own dependency group instead, such as `uv add --group docs marimo-md-export`, pass `--group docs` to `uv run` and `uv sync` below.

Then build the notebook's page before the site:

```sh
uv run marimo-md-export notebook.py docs/notebook.md
uv run zensical build
```

This runs `marimo-md-export` to produce a markdown page (with cell outputs injected) at `docs/notebook.md`, then builds the site.
The notebook imports your working tree (uv installs your package in editable mode), so the page matches the code you are documenting.

!!! tip
    Wrap these commands in a [just](https://github.com/casey/just) recipe, Makefile target or nox session, so that local builds and CI run the same steps.

### Building in CI

The same commands run in CI, after installing the project's environment from the lockfile:

```sh
uv sync --locked
uv run marimo-md-export notebook.py docs/notebook.md
uv run zensical build
```

The rest of the site is built from the checked-out code, so the notebook should be too: a page that imported a different version of your package could disagree with the pages around it.
If the site should document the latest release rather than unreleased work on `main`, deploy it when a release is published, so the checkout is the release tag.
Builds on pull requests can still run without deploying, so broken docs fail before merge.

### Stand-alone notebooks in the docs

Stand-alone notebooks might be preferable if you want users to be able to download and run them easily, e.g. for starter-templates or recipes.

This introduces a slight problem, though: you want the docs to render your working tree, but a reader who downloads the notebook needs a script block that works without your checkout.
Of the two ways of [importing your own package](#importing-your-own-package), a path source gives you the first and the published package gives you the second.

One possible solution is to declare the published package in the script metadata, but run `marimo-md-export` in an isolated environment that installs the working tree in place of your package, plus the script block's other dependencies.

For example, if the script's metadata is

```python
# /// script
# dependencies = ["marimo", "numpy", "pandas", "mypackage>=1.2"]
# ///
```

your docs build could run

```sh
uv run --isolated --no-project --with-editable . --with numpy --with pandas \
  --with marimo-md-export marimo-md-export notebook.py docs/notebook.md
```

The `--with` flags are the script block's dependencies, minus your own package, which `--with-editable .` installs from the working tree; `marimo` comes with `marimo-md-export`.
This replaces `--sandbox`, which would install the published package instead.

This way, someone downloading `notebook.py` can run it as a stand-alone script as usual, using published versions only, but your docs build always runs against the local checkout.

[python-package-template](https://github.com/jmarshrossney/python-package-template) generates the `--with` flags from each notebook's script block, so they cannot drift from it.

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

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

Install `marimo-md-export` into your project's environment.

=== "uv"

    ```sh
    uv add --group dev marimo-md-export
    ```

=== "pip"

    ```sh
    pip install marimo-md-export
    ```

    Then manually add `marimo-md-export` to a dependency group in `pyproject.toml`.

You almost certainly want it as a development dependency (`--dev`), or as part of a docs group (swap `--dev` for `--docs`), so it is not installed by users of your package:

Alternatively, if you prefer to install tools globally rather than on a per-project basis, you can do so:

=== "uv"

    ```sh
    uv tool install marimo-md-export
    ```

=== "pip"

    ```sh
    pipx install marimo-md-export
    ```

### Usage

Assuming `notebook.py` is a marimo notebook in the working directory,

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

In the example above, the notebook's dependencies (`marimo` and others) are installed in the same Python environment as `marimo-md-export`.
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

For stand-alone notebooks, you can also run

```sh
uvx marimo-md-export notebook.py output.md --sandbox
```

which does not require `marimo-md-export` to be installed at all.

### Path dependencies

If notebooks depend on the project's own package (likely) then this must also be declared in the script block.
This could be through a path source pointing to the root of the local package.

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

## Integrating with documentation

`marimo-md-export` is designed to produce markdown pages for static site generators like [mkdocs](https://www.mkdocs.org/) or [zensical](https://zensical.org/).

My suggestion is to use a command runner like [`just`](https://github.com/casey/just) to specify the documentation build process. converts your notebook(s) before building the site.

### Exporting locally

The easiest approach is to run the export locally and commit the exported markdown files, then build the docs as usual in CI.

Install `marimo-md-export` as a development dependency so the lockfile pins its version.

Then build the notebook's page before the site:

```sh
uv run marimo-md-export notebook.py docs/notebook.md
uv run zensical build
```

### Building in CI

One might reasonably prefer to run the export and documentation build steps together in CI.
This way, export failures can be caught easily, and the exported notebooks (which may be quite large) need to be committed. 

```sh
uv sync --locked
uv run marimo-md-export notebook.py docs/notebook.md
uv run zensical build
```

### Stand-alone notebooks in the docs

Stand-alone notebooks might be preferable if you want users to be able to download and run them easily, e.g. for starter-templates or recipes.

This introduces a slight problem, though: you want the docs to render your working tree, but a path dependency would break the notebook for someone who downloads and tries to run it themselves.

One possible solution is to declare the published, installable package in the script metadata, but run `marimo-md-export` in an isolated environment that installs the working tree in its place.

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

In the above,

- `--with-editable .` installs `mypackage` from the working tree
- `marimo` is pulled in by `marimo-md-export`.
- The `--with` flags are the script block's dependencies, minus `marimo` and `mypackage`
- There is no `--sandbox`, since that would install the `mypackage>=1.2` from PyPI instead.

This way, someone downloading `notebook.py` can run it as a stand-alone script as usual, using published versions only, but your docs build always runs against the local checkout.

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
If figures appear as placeholder comments, see [Plotly figures appear as placeholder comments](#plotly-figures-appear-as-placeholder-comments).

## Troubleshooting

### A cell fails with `ModuleNotFoundError`

`marimo-md-export` runs the notebook, so the notebook's dependencies must be installed wherever it runs.
Without `--sandbox`, that is the environment of the first `marimo` on your `PATH`: your project's, when run with `uv run` or an activated venv (see [Notebooks in a project](#notebooks-in-a-project)).
With `--sandbox`, it is an environment built from the notebook's script block, so declare them there (see [Stand-alone notebooks](#stand-alone-notebooks)).

`uvx` puts its own environment first on `PATH`, so without `--sandbox` the notebook runs there rather than in your project's.
Add the notebook's dependencies with `--with`, or pass `--sandbox`:

```sh
uvx --with numpy --with pandas marimo-md-export notebook.py output.md
```

### My docs show the released version of my package

With `--sandbox`, the notebook imports your package as its script block declares it, so the page shows the published version, not your working tree.
The export also fails before the first release, or before a pinned tag is pushed.

To render the working tree, there are three options:

- Run `marimo-md-export` in the project's environment, without `--sandbox` (see [Notebooks in a project](#notebooks-in-a-project)).
- Declare your package with a path source in the script block (see [Importing your own package](#importing-your-own-package)).
- Keep the published package in the script block, and install the working tree in its place when building the docs (see [Stand-alone notebooks in the docs](#stand-alone-notebooks-in-the-docs)).

### Plotly figures appear as placeholder comments

Rasterising plotly figures needs the `plotly` extra, which installs [kaleido](https://github.com/plotly/Kaleido) alongside `marimo-md-export`, while `plotly` itself must be installed wherever the notebook runs.
See [Plotly figures](#plotly-figures).

kaleido also needs a Chromium-based browser (Chrome, Chromium, Edge, Brave or Vivaldi).
If yours is not found, point `BROWSER_PATH` at it, or run `kaleido_get_chrome` to download one.

### Some `mo.md()` cells show their code

"Normal" `mo.md("""...""")` cells are converted directly to markdown.
However, cells of the form `mo.md(f"""...{value}...""")` leave a visible ` ```python {.marimo}` block in the exported markdown, with the exported content underneath.

This is due to behaviour of `marimo export md`, i.e. marimo itself, not `marimo-md-export`.
When marimo writes the markdown export it tries to read the text of each `mo.md()` call straight out of the source, without running the notebook.
That only works for cells that

1. Comprise a single bare `mo.md(...)` statement
2. Depend on `mo` and nothing else
3. Don't define any variables
4. Contain a single string literal

Any cells that don't satisfy these conditions are left as code blocks.
This includes:

- `mo.md` cells containing f-strings with variable interpolation
- cells that compute a value before calling `mo.md()`

If this is undesirable, the code cell can be hidden using `hide_code=True`.

### Math is broken for `mo.md()` inside a layout helper

When `mo.md()` is nested inside a layout helper such as `mo.hstack`, `mo.vstack` or `mo.accordion`, the cell's output is the *layout*, not markdown, and it gets injected into the exported markdown document as HTML.

For docs sites this HTML should render nicely, so this isn't really a problem unless you're viewing the exported markdown using a tool that doesn't render HTML.

The main issue I've encountered in such cases is that **math gets wrapped in `<marimo-tex>` tags with non-standard delimiters**, e.g.

```html
<div style='display: flex;...'><span class="markdown prose dark:prose-invert contents"><span
class="paragraph">nested: <marimo-tex class="arithmatex">||(\beta_{42}||)</marimo-tex></span></span></div>
```

This fails to render unless you register the necessary delimiters with your math renderer.
E.g. for this Zensical site I add the following:

=== "KaTeX"

    ```js
    renderMathInElement(body, {
      delimiters: [
        { left: "$$",  right: "$$",  display: true },
        { left: "$",   right: "$",   display: false },
        { left: "||(", right: "||)", display: false },
        { left: "||[", right: "||]", display: true },
      ],
    })
    ```

=== "MathJax"

    ```js
    window.MathJax = {
      tex: {
        inlineMath: [["\\(", "\\)"], ["||(", "||)"]],
        displayMath: [["\\[", "\\]"], ["||[", "||]"]],
        processEscapes: true,
        processEnvironments: true
      },
      options: {
        ignoreHtmlClass: ".*|",
        processHtmlClass: "arithmatex"
      }
    };
    ```

See the [Zensical docs](https://zensical.org/docs/authoring/math/) for further guidance.

### LaTeX braces inside f-strings

In an f-string, `{` and `}` are interpolation syntax, so LaTeX braces need to be doubled:

```python
x = 42

mo.md(rf"""
Wrong:   $\sigma_{x}$      renders as \sigma_42
Right:   $\sigma_{{x}}$    renders as \sigma_x
""")
```

A single `{x}` interpolates the variable rather than producing a LaTeX group, so you usually get valid-but-wrong math rather than an error.

### Interactive elements don't get exported

As of version 0.10.0, `marimo-md-export` runs the HTML export with `MARIMO_NO_JS=true`, so marimo renders outputs as it would for a viewer with no JavaScript.
This change was made so that `mo.md` cells behave better, emitting markdown in almost all cases rather than HTML that needed to be handled separately in common cases like f-strings.

The problem with this is that if your static docs page includes a link to the export HTML notebook, you might want that to contain the dynamic components.
If this affects you, feel free to open an issue.

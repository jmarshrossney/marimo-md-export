# User guide

## Prerequisites

`marimo-md-export` requires notebooks to be in `.py` format.[^1]
Take a look at the [example notebook](https://github.com/jmarshrossney/marimo-md-export/blob/main/examples/notebook.py) or the [marimo docs](https://marimo.io/) to familiarise yourself with the structure and syntax.

[^1]: Using `.py` format as the notebook source means you can take advantage of Python tooling (linters, type checkers etc.) and `python notebook.py` just works.

It is _strongly_ recommended to install [`uv`](https://docs.astral.sh/uv/getting-started/installation/); beyond the basic installation and usage, much of this guide depends on it.

## Installation

Install `marimo-md-export` into your project's environment.
You almost certainly want it in a development group (`--group dev`), or a docs group (`--group docs`), so it is not installed by users of your package.

=== "uv"

    ```sh
    uv add --group dev marimo-md-export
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

=== "pipx"

    ```sh
    pipx install marimo-md-export
    ```

## Basic usage

This assumes the notebook lives in a project whose environment (e.g. `.venv`) has `marimo` and everything the notebook imports, including your own package.
Without `--sandbox`, `marimo-md-export` runs the notebook with the first `marimo` on your `PATH`, so run it with `uv run` or with the environment activated.
This also applies if you installed `marimo-md-export` globally.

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

## Integrating with documentation

`marimo-md-export` is designed to produce markdown pages for static site generators like [mkdocs](https://www.mkdocs.org/) or [zensical](https://zensical.org/).
Throughout this guide we assume zensical is the static site generator.

### Local export

The easiest approach is to run the export locally and commit the exported markdown files, then build the docs as usual in CI.

Locally, export the notebook and commit the markdown file and its assets directory:

```sh
uv run marimo-md-export notebook.py docs/notebook.md
```

In CI, build the site from the committed pages:

```sh
uv run zensical build
```

### Export in CI

One might reasonably prefer to run the export and documentation build steps together in CI.
This way, export failures can be caught easily, and the exported notebooks (which may be quite large) don't need to be committed.

Add `docs/notebook.md` and its assets directory, `docs/notebook_assets/`, to `.gitignore`, and add the following to the docs build workflow.

```sh
uv sync --locked
uv run marimo-md-export notebook.py docs/notebook.md
uv run zensical build
```

### Tabs

`mo.ui.tabs` is exported as [`pymdownx.blocks.tab`](https://facelessuser.github.io/pymdown-extensions/extensions/blocks/plugins/tab/) blocks, one per tab, which the site must enable.
In `zensical.toml`, with `alternate_style` to match `pymdownx.tabbed`:

```toml
[project.markdown_extensions."pymdownx.blocks.tab"]
alternate_style = true
```

In `mkdocs.yml`:

```yaml
markdown_extensions:
  - pymdownx.blocks.tab:
      alternate_style: true
```

Without it, the page shows the `/// tab | ...` lines as text.
Each tab's content is exported as the same object would be on its own, so a DataFrame becomes a table and a figure an image, and a `mo.ui.tabs` inside a tab becomes a nested set.
With `content.tabs.link` in the theme's features, tabs with the same label switch together across the page.

## Stand-alone notebooks

So far we have assumed the notebook runs in your project's environment, in which its dependencies (`marimo` and others) must be installed.
Following [PEP 723](https://peps.python.org/pep-0723/), notebooks can instead declare their own dependencies in the [script block](https://docs.astral.sh/uv/guides/integration/marimo/#using-marimo-with-inline-script-metadata), e.g.

```python
# /// script
# dependencies = ["marimo", "numpy", "pandas"]
# ///
```

This keeps notebooks self-contained and portable; they can be run in a dedicated environment built from their script block (see the [uv docs](https://docs.astral.sh/uv/guides/scripts/#declaring-script-dependencies) or [marimo docs](https://docs.marimo.io/guides/package_management/sandboxes/) for more on this).
Stand-alone notebooks might be preferable if you want users to be able to download and run them easily, e.g. for starter-templates or recipes.

To convert stand-alone notebooks, pass the `--sandbox` flag to `marimo-md-export`, which needs [uv](https://docs.astral.sh/uv/) on your `PATH`:

```sh
marimo-md-export notebook.py output.md --sandbox
```

With `--sandbox`, `marimo-md-export` does not need to be installed in your project at all:

```sh
uvx marimo-md-export notebook.py output.md --sandbox
```

If notebooks depend on the project's own package (likely if it is part of the documentation) then this must also be declared in the script block.
There are two ways to do this.

### Path sources

For local testing, the most convenient approach is probably to use a path source pointing to the local package, e.g.

```python
# /// script
# dependencies = ["marimo", "mypackage"]
#
# [tool.uv.sources]
# mypackage = { path = "../", editable = true }
# ///
```

Note that the path is relative to the notebook's directory, so in the above example the notebook lives in a subdirectory of the package root.

The trade-off is that the notebook is no longer portable, so before publishing or sharing you will probably want to replace the path source with a published release, or a git source pinned to a tag.
The page then shows that version rather than your working tree (see [My docs show the released version of my package](#my-docs-show-the-released-version-of-my-package)).

Having both a portable notebook and a page built from your working tree needs a different approach.

### Published package, working tree in the docs

To keep such a notebook portable while the docs still render your working tree, declare the published package in the script metadata, but run `marimo-md-export` in an isolated environment that installs the working tree in its place.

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

- `--with-editable .` installs `mypackage` from the working tree.
- `marimo` is pulled in by `marimo-md-export`.
- The `--with` flags are the script block's dependencies, minus `marimo` and `mypackage`.
- There is no `--sandbox`, since that would install `mypackage>=1.2` from PyPI instead.

This way, someone downloading `notebook.py` can run it as a stand-alone script as usual, using published versions only, but your docs build always runs against the local checkout.

## Controlling the output

Marker comments in a cell's code, such as `# @suppress`, and marimo's own `hide_code`, control how that cell appears in the export.
Markers stay in the code shown on the page.

### Hide code

`marimo-md-export` respects `hide_code`: a cell decorated with `@app.cell(hide_code=True)` (which the marimo editor does when you hide a cell's code) will have its code omitted from the export, while its outputs are still rendered.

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
The extra must be installed alongside `marimo-md-export`, because it is used after the notebook has run.
The library the notebook uses must be installed wherever the notebook runs: the project's environment, or the script block with `--sandbox`.

### Plotly figures

Plotly figures can be rasterised to PNG during export, but this requires installing with the `plotly` extra, which installs [kaleido](https://github.com/plotly/Kaleido).
`plotly` itself must be installed wherever the notebook runs.
With `--sandbox`, that means `plotly` in the script block and the extra on `marimo-md-export`, for example:

```sh
uvx --from "marimo-md-export[plotly]" marimo-md-export notebook.py output.md --sandbox
```

kaleido also needs a Chromium-based browser.
If figures appear as placeholder comments, see [Plotly figures appear as placeholder comments](#plotly-figures-appear-as-placeholder-comments).

## Troubleshooting

### A cell fails with `ModuleNotFoundError`

`marimo-md-export` runs the notebook, so the notebook's dependencies must be installed wherever it runs.
Without `--sandbox`, that is the environment of the first `marimo` on your `PATH`: your project's, when run with `uv run` or an activated venv (see [Basic usage](#basic-usage)).
With `--sandbox`, it is an environment built from the notebook's script block, so declare them there (see [Stand-alone notebooks](#stand-alone-notebooks)).

`uvx` puts its own environment first on `PATH`, so without `--sandbox` the notebook runs there rather than in your project's.
Add the notebook's dependencies with `--with`, or pass `--sandbox`:

```sh
uvx --with numpy --with pandas marimo-md-export notebook.py output.md
```

### My docs show the released version of my package

With `--sandbox`, the notebook imports your package as its script block declares it, so the page shows the published version, not your working tree.
The export also fails before the first release.

To render the working tree, there are three options:

- Run `marimo-md-export` in the project's environment, without `--sandbox` (see [Basic usage](#basic-usage)).
- Declare your package with a path source in the script block (see [Path sources](#path-sources)).
- Keep the published package in the script block, and install the working tree in its place when building the docs (see [Published package, working tree in the docs](#published-package-working-tree-in-the-docs)).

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

This fails to render unless you register these delimiters with your math renderer, for example as below.
This site uses the KaTeX version.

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

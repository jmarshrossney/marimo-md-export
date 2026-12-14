# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "marimo",
#     "matplotlib==3.10.9",
#     "numpy==2.4.4",
#     "pandas==3.0.2",
#     "graphviz",
#     "kaleido==1.5.2",
#     "plotly==7.2.0",
# ]
#
# [tool.marimo-md-export]
# output = "docs/example.md"
#
# [tool.marimo-md-export.frontmatter]
# description = "A proof of principle for marimo-md-export."
# ///
# ruff: noqa: B018, E501, F841, RUF001, RUF003, RUF100

import marimo

__generated_with = "0.26.0"
app = marimo.App(app_title="Example notebook")


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    # Example notebook

    This notebook serves as a proof of principle for `marimo-md-export`.

    You can view the original notebook at [`examples/notebook.py`](https://github.com/jmarshrossney/marimo-md-export/blob/main/examples/notebook.py).
    It is converted to this page by `just docs-notebooks`, which runs `marimo-md-export` through [`dev/notebooks.py`](https://github.com/jmarshrossney/marimo-md-export/blob/main/dev/notebooks.py).
    """)


@app.cell
def _():
    import sys

    import marimo as mo
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd

    return mo, np, pd, plt, sys


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Figures

    By default, figures are written to the output's assets directory as image files.
    Pass `--self-contained` to embed them directly in the markdown as base64 data URIs.
    """)


@app.cell
def _(np, plt):
    x = np.linspace(0, 4 * np.pi, 300)
    fig, ax = plt.subplots(figsize=(7, 3))
    ax.plot(x, np.sin(x), label=r"$\sin(x)$")
    ax.plot(x, np.exp(-x / 6) * np.sin(x), label=r"$e^{-x/6}\sin(x)$", ls="--")
    ax.set_xlabel("x")
    ax.legend()
    fig
    return (x,)


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    Plotly figures are rasterised to PNG, provided the `plotly` extra is installed (`marimo-md-export[plotly]`).
    The exported image is static, so hover, zoom and the other interactive features are lost.
    """)


@app.cell
def _(np, x):
    import plotly.graph_objects as go

    pfig = go.Figure()
    pfig.add_scatter(x=x, y=np.sin(x), name="sin(x)")
    pfig.add_scatter(x=x, y=np.exp(-x / 6) * np.sin(x), name="damped", line_dash="dash")
    pfig.update_layout(width=700, height=300, margin=dict(l=40, r=20, t=20, b=40))
    pfig


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Tables
    """)


@app.cell
def _(np, pd, x):
    df = pd.DataFrame(
        {
            "Quantity": ["Mean", "Variance", "Skewness"],
            "sin(x)": [0.0, 0.5, 0.0],
            "damped": [
                round(float(np.mean(np.exp(-x / 6) * np.sin(x))), 4),
                round(float(np.var(np.exp(-x / 6) * np.sin(x))), 4),
                None,
            ],
        }
    )
    df
    return (df,)


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Console output
    """)


@app.cell
def _(np, x):
    print(f"Number of points: {len(x)}")
    print(f"x range: [{x[0]:.4f}, {x[-1]:.4f}]")
    print(f"Mean of sin(x): {np.mean(np.sin(x)):.6f}")


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## String output

    Returning a string from a cell preserves escape sequences like `
    ` as actual
    newlines in the exported markdown.
    """)


@app.cell
def _():
    "Line one\nLine two\nLine three"


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Dynamic markdown

    `mo.md()` with f-strings embeds computed values into rendered markdown.
    This is distinct from plain `print()` or returning a string — the output
    is styled as markdown (bold, italics, headers) rather than preformatted
    text.
    """)


@app.cell
def _(mo, np):
    pi_hat = 4 * np.sum(1 / (1 + ((np.arange(1, 10001) - 0.5) / 10000) ** 2)) / 10000
    mo.md(
        f"Estimate: **{pi_hat:.10f}**  \n"
        f"True π:   **{np.pi:.10f}**  \n"
        f"Error:    {abs(pi_hat - np.pi):.2e}"
    )


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    This also works inside fenced code blocks.
    For example,

    ````python
    mo.md(f'''
    ```python
    n_points = {len(x)}
    ```
    ''')
    ````

    becomes
    """)


@app.cell(hide_code=True)
def _(mo, x):
    mo.md(f"""
    ```python
    n_points = {len(x)}
    ```
    """)


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    LaTeX math survives interpolation as ordinary `$...$` and `$$...$$`.
    Note that LaTeX braces must be doubled inside an f-string, since a single
    `{...}` is interpolation syntax.
    """)


@app.cell
def _(mo, x):
    mo.md(rf"""
    The samples span $x \in [{x.min():.0f}, {x.max():.0f}]$, over which

    $$
    \int_{{{x.min():.0f}}}^{{{x.max():.0f}}} \sin(t) \, dt
      = \cos({x.min():.0f}) - \cos({x.max():.0f})
    $$
    """)


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## JSON outputs

    Returning a dict or list from a cell produces a Python-style formatted output
    using `pprint`.
    """)


@app.cell
def _():
    {"name": "damped sinusoid", "amplitude": 1.0, "decay_rate": 0.167}


@app.cell
def _(x):
    [round(float(xi), 4) for xi in x[:5]]


@app.cell
def _():
    {
        "experiment": "damped sinusoid",
        "parameters": {
            "amplitude": 1.0,
            "decay_rate": 0.167,
            "frequency": 1.0,
        },
        "results": {
            "samples": 300,
            "range": [0.0, 12.5664],
            "statistics": {
                "mean": 0.0,
                "variance": 0.5,
                "converged": True,
            },
        },
        "tags": ["oscillation", "damping", "physics"],
    }


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Errors

    Cells that raise exceptions produce error output with traceback.
    A cell that raises on purpose is marked with `# @raises`, optionally naming the exception; any other cell that raises fails the export.
    """)


@app.cell
def _():
    # @raises ValueError
    raise ValueError("This cell demonstrates error output handling")


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    Output written to `sys.stderr` is captured separately from stdout.
    """)


@app.cell
def _(sys, x):
    sys.stderr.write(f"Warning: computing over {len(x)} points\n")


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## SVG graphics

    Inline SVG rendered via `mo.Html`.
    """)


@app.cell
def _(mo):
    mo.Html("""<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">
    <rect x="5" y="5" width="190" height="90" fill="#4a9eff" rx="10"/>
    <text x="100" y="55" text-anchor="middle" fill="white" font-size="14">SVG Image</text>
    </svg>""")


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Graphviz graphs

    Graphs created with the `graphviz` package render as SVG and display
    correctly in the exported markdown.
    """)


@app.cell
def _():
    from graphviz import Digraph

    dot = Digraph()
    dot.node("A", "Start")
    dot.node("B", "Process")
    dot.node("C", "End")
    dot.edges(["AB", "BC"])
    dot


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Mermaid diagrams

    Mermaid code fences inside `mo.md()` cells pass through to the exported
    markdown and render on platforms with mermaid support (GitHub, MkDocs with
    pymdownx, etc.).
    """)


@app.cell
def _(mo):
    mo.md("""
    ````
    ```mermaid
    graph TD
        A[Start] --> B[Process]
        B --> C[End]
    ```
    ````

    ```mermaid
    graph TD
        A[Start] --> B[Process]
        B --> C[End]
    ```
    """)


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Admonitions

    Marimo admonitions using the `/// type | title` syntax are automatically
    converted to MkDocs/Zensical-compatible `!!! type "title"` format during
    export.
    """)


@app.cell
def _(mo):
    # NOTE: The adminitions enclosed in backticks are supposed to show what the source looks
    # like to the user, but they are also converted to Zensical !!! syntax in the rendered
    # docs - quite confusing.
    mo.md("""
    ```
    /// note | Important Information
    This is a note admonition. It supports **bold**, *italic*, and other
    markdown formatting inside the block.
    ///
    ```

    /// note | Important Information
    This is a note admonition. It supports **bold**, *italic*, and other
    markdown formatting inside the block.
    ///

    ```
    /// tip
    Admonitions without a title also work — the title is simply omitted.
    ///
    ```

    /// tip
    Admonitions without a title also work — the title is simply omitted.
    ///
    """)


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Layout helpers

    A bare `mo.md()` call exports as plain markdown, but nesting it inside a
    layout helper such as `mo.hstack` makes the *layout* the cell's output.
    That is injected as HTML, and any math inside it is wrapped in
    `<marimo-tex>` tags with `||(`/`||)` delimiters rather than `$...$`.

    It renders correctly if those delimiters are registered with your math
    renderer, but the markdown source is no longer readable on its own — so
    prefer a bare `mo.md()` call where you can.
    """)


@app.cell
def _(mo):
    mo.hstack(
        [
            mo.md(r"""Euler: $e^{i\pi} + 1 = 0$"""),
            mo.md(r"""Gauss: $\int_{-\infty}^{\infty} e^{-t^2} dt = \sqrt{\pi}$"""),
        ],
        justify="start",
        gap=2,
    )


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Tabs

    `mo.ui.tabs` exports as `pymdownx.blocks.tab` blocks, one per tab, and each tab's content is handled as a cell output would be.
    Enable `pymdownx.blocks.tab` in your docs configuration, with `alternate_style = true` to match `pymdownx.tabbed`.
    """)


@app.cell
def _(df, mo):
    mo.ui.tabs(
        {
            "Table": df,
            "Markdown": mo.md(
                "Markdown with **bold** text and a [link](https://marimo.io)."
            ),
            "HTML": mo.Html(
                "<div><p>Nested <em>HTML</em>:</p><ul><li>one</li><li>two</li></ul></div>"
            ),
        }
    )


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Multiple outputs

    A cell with both console output and an expression result.
    """)


@app.cell
def _(np, x):
    print(f"Computing statistics for {len(x)} points...")
    np.mean(np.sin(x))


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Long line outputs

    This cell produces output with very long lines to demonstrate overflow wrapping.
    """)


@app.cell
def _():
    print(
        "A very long line that exceeds the typical container width, stretching well beyond what fits on a single line. In this case the text should scroll, not wrap! "
    )


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    You can pass `--overflow scroll` to the CLI to switch the global behaviour from wrapping to scrolling.
    Note, however, that JSON outputs (lists, dicts, tuples) won't be affected by this.

    You can also control overflow on a per-cell basis.

    Add `# @scroll` to a cell to force horizontal scrolling for its output, regardless of the global `--overflow` setting.
    """)


@app.cell
def _():
    # @scroll
    print(
        "A very long line that exceeds the typical container width, stretching well beyond what fits on a single line. In this case the text should scroll, not wrap! "
    )


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Hiding code

    Marking a cell with `@app.cell(hide_code=True)` (as the marimo editor does when you hide a cell's code) omits its code block from the export while still rendering its output.

    The cell below is annotated with `hide_code=True`, so only its output — a figure — appears:
    """)


@app.cell(hide_code=True)
def _(np, plt, x):
    _fig, _ax = plt.subplots(figsize=(7, 3))
    _ax.plot(x, np.cos(x), color="tab:green")
    _ax.set_xlabel("x")
    _ax.set_title(r"$\cos(x)$")
    _fig


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Suppressing outputs

    Adding `# @suppress` to a cell prevents its **output** from appearing in the exported markdown. The cell itself will still appear.
    """)


@app.cell
def _():
    # @suppress
    print("This is just for debugging - no need to include in the docs!")


@app.cell(hide_code=True)
def _(mo):
    mo.md("""
    ## Open in molab badge

    The badge below opens this notebook in [molab](https://molab.marimo.io/) (Marimo's version of Google Colab).

    [![Open in molab](https://marimo.io/molab-shield.svg)](https://molab.marimo.io/github/jmarshrossney/marimo-md-export/blob/main/examples/notebook.py)

    This is acheived with the following markdown, inside a `mo.md()` cell.

    ```markdown
    [![Open in molab](https://marimo.io/molab-shield.svg)](https://molab.marimo.io/github/<owner>/<repo>/blob/<branch>/<path/to/notebook.py>)
    ```

    For molab to show outputs, you also need to commit the session snapshot that `marimo export session notebook.py` writes to `__marimo__/session/`.
    Append `/wasm` to the URL for a WebAssembly preview.
    """)


if __name__ == "__main__":
    app.run()

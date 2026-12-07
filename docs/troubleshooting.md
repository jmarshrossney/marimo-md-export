# Troubleshooting

## A cell fails with `ModuleNotFoundError`

`marimo-md-export` runs the notebook, so the notebook's dependencies must be installed wherever it runs.
Without `--sandbox`, that is the environment of the first `marimo` on your `PATH`: your project's, when run with `uv run` or an activated venv (see [Notebooks in a project](user_guide.md#notebooks-in-a-project)).
With `--sandbox`, it is an environment built from the notebook's script block, so declare them there (see [Stand-alone notebooks](user_guide.md#stand-alone-notebooks)).

`uvx` puts its own environment first on `PATH`, so without `--sandbox` the notebook runs there rather than in your project's.
Add the notebook's dependencies with `--with`, or pass `--sandbox`:

```sh
uvx --with numpy --with pandas marimo-md-export notebook.py output.md
```

## My docs show the released version of my package

With `--sandbox`, the notebook imports your package as its script block declares it, so the page shows the published version, not your working tree.
The export also fails before the first release, or before a pinned tag is pushed.

To render the working tree, there are three options:

- Run `marimo-md-export` in the project's environment, without `--sandbox` (see [Notebooks in a project](user_guide.md#notebooks-in-a-project)).
- Declare your package with a path source in the script block (see [Importing your own package](user_guide.md#importing-your-own-package)).
- Keep the published package in the script block, and install the working tree in its place when building the docs (see [Stand-alone notebooks in the docs](user_guide.md#stand-alone-notebooks-in-the-docs)).

## Plotly figures appear as placeholder comments

Rasterising plotly figures needs the `plotly` extra, which installs [kaleido](https://github.com/plotly/Kaleido) alongside `marimo-md-export`, while `plotly` itself must be installed wherever the notebook runs.
See [Plotly figures](user_guide.md#plotly-figures).

kaleido also needs a Chromium-based browser (Chrome, Chromium, Edge, Brave or Vivaldi).
If yours is not found, point `BROWSER_PATH` at it, or run `kaleido_get_chrome` to download one.

## Some `mo.md()` cells show their code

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

## Math is broken for `mo.md()` inside a layout helper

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

## LaTeX braces inside f-strings

In an f-string, `{` and `}` are interpolation syntax, so LaTeX braces need to be doubled:

```python
x = 42

mo.md(rf"""
Wrong:   $\sigma_{x}$      renders as \sigma_42
Right:   $\sigma_{{x}}$    renders as \sigma_x
""")
```

A single `{x}` interpolates the variable rather than producing a LaTeX group, so you usually get valid-but-wrong math rather than an error.

## Interactive elements don't get exported

As of version 0.10.0, `marimo-md-export` runs the HTML export with `MARIMO_NO_JS=true`, so marimo renders outputs as it would for a viewer with no JavaScript.
This change was made so that `mo.md` cells behave better, emitting markdown in almost all cases rather than HTML that needed to be handled separately in common cases like f-strings.

The problem with this is that if your static docs page includes a link to the export HTML notebook, you might want that to contain the dynamic components.
If this affects you, feel free to open an issue.


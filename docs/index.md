# marimo-md-export

## What this is

A CLI tool that wraps [`marimo export`](https://docs.marimo.io/guides/exporting/), extracts rendered outputs from the HTML export, and injects them into the markdown export for every cell.
The result is a markdown document with figures, tables, console output, and other outputs.

## Quickstart

```sh
uvx marimo-md-export notebook.py notebook.md --sandbox
```

This writes `notebook.md`, with the cell outputs, and a `notebook_assets/` directory beside it.
`--sandbox` runs the notebook in an environment built from its [script block](https://docs.astral.sh/uv/guides/integration/marimo/#using-marimo-with-inline-script-metadata), so its dependencies don't need installing alongside `marimo-md-export` (see [Python environments](user_guide.md#python-environments)).

See the [User guide](user_guide.md) for installation, integrating with a docs site, and controlling the output.

## Motivations

Marimo supports markdown representations of notebooks (e.g. through `marimo export md`), which can be integrated into markdown-based static site generators like [`mkdocs`](https://www.mkdocs.org/) or [`zensical`](https://zensical.org/).
However, the markdown representation doesn't include cell outputs such as plots, tables, console output, errors, etc.[^1]

[^1]:
    Of course, you could use the HTML representation (`marimo export html`) directly in the site, but you'll lose the layout (e.g. header, navigation, side-bar, footer) and theming (colours, fonts).
    You could also embed the HTML in an iframe but it looks shite.

Essentially, `marimo-md-export` is a **stop-gap solution** for me to easily integrate marimo notebooks into zensical documentation, up until the plugin system in zensical matures and/or tools like [`mkdocs-marimo`](https://marimo-team.github.io/mkdocs-marimo/) support this out of the box.

## How it works

1. Runs `marimo export md` to produce a markdown representation of the notebook (_without_ rendered outputs!), with cell sources in fenced ` ```python {.marimo}` blocks.
2. Runs `marimo export html` to produce the fully-rendered HTML (with executed outputs). This is the only step that executes the notebook, and it runs with `MARIMO_NO_JS=true` so that outputs are rendered for a reader without JavaScript.
3. Collects all fenced code blocks from the markdown export.
4. Matches each cell to its rendered output in the HTML export by hashing the cell source.
5. Injects each output into the markdown immediately after its code block, labelled with the cell's marimo ID.
6. Writes sidecar assets under `{output_stem}_assets/`: the intermediate HTML as `notebook.html`, and figures as `figure-1.png`, `figure-2.svg`, and so on.

Different cell outputs are handled as follows:

- `mo.md()` outputs are emitted as plain markdown, including f-strings: interpolated values are substituted, and math stays as `$...$`.
- Figures are written to the assets directory and linked with `![alt](path)`, or embedded as base64 `<img>` tags if `--self-contained` is given. (Plotly figures require the `plotly` extra).
- Tables are converted to GFM markdown tables where possible, falling back to raw HTML for tables with merged cells.
- Console output (stdout and stderr) is captured and rendered as `<pre>` blocks.
- JSON values (dicts, lists) are pretty-printed in code blocks, with marimo type prefixes stripped.
- SVG graphics and other HTML outputs are passed through as-is.
- Unsupported output types (vega, jupyter widgets, etc.) produce placeholder comments.
- The outputs of any cells marked with `# @suppress` are ignored (but the cell itself still appears).
- If a cell is marked `# @raises`, error outputs are rendered as plain-text `<pre>` blocks with the traceback and exception message, rather than failing the export.

The [example page](example.md) shows how these look in practice.

## Caveats

**Some output types are not fully supported.**

Vega charts, Jupyter widgets, and other rich outputs cannot be rendered in static markdown.
These produce a placeholder comment (e.g. `<!-- unsupported output type: application/vnd.vega.v5+json -->`).

`mo.ui` widgets have no working form in a static page, so sliders, buttons and the like are exported as inert markup.

**Exported documents can be large and unwieldy.**

Exporting notebooks with extensive output can lead to large and noisy diffs if tracked under source control.
With `--self-contained` enabled, figures are stored as base64-encoded PNGs inline in the markdown, so the file size can become quite large.

Some suggestions:

- Do not commit generated notebooks to source control; instead, generate them in the documentation workflow.
- Prefer the default `--no-self-contained` option with an external assets directory so the markdown page stays small.
- Consider using `# @suppress` in cells whose outputs you don't need.

**Some outputs just look bad.**

Not everything renders nicely, sorry.
Some things might reasonably be improved through further development of this tool, but for very complex outputs you might just consider providing a link to the full HTML version of the marimo notebook for viewing the full interactive output.

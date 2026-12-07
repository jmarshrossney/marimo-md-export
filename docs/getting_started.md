# Getting Started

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

### Plotly figures

Plotly figures are rasterised to PNG with [kaleido](https://github.com/plotly/Kaleido), which is an optional extra because it drives a headless browser:

```sh
uv add "marimo-md-export[plotly]"
```

Rendering needs a Chromium-based browser (Chrome, Chromium, Edge, Brave or Vivaldi).
If yours is not found, point `BROWSER_PATH` at it, or run `kaleido_get_chrome` to download one.
Without the extra, each plotly figure is replaced by a placeholder comment.

The exported figures are static, and will stay that way: interactivity depends on the site's theme and JavaScript, which is out of scope here.
For interactive figures, use [`mkdocs-marimo`](https://marimo-team.github.io/mkdocs-marimo/), or link to the live notebook with an [Open in molab badge](example.md#open-in-molab-badge).

## Usage

### Write your notebook

This tool requires marimo notebooks in `.py` format (not `.md`).[^1]

[^1]: Using `.py` format as the notebook source means you can take advantage of Python tooling (linters, type checkers etc.) and `python notebook.py` just works.

Take a look at the [example notebook](https://github.com/jmarshrossney/marimo-md-export/blob/main/examples/notebook.py), or see the [Marimo docs](https://docs.marimo.io/) for guidance.

### Curate what's visible in the export

`marimo-md-export` respects `hide_code`: a cell decorated with `@app.cell(hide_code=True)` (which the marimo editor does when you hide a cell's code) will be omitted from the export, while its outputs are still rendered.

Cell outputs are rendered in the export by default.
If a cell produces output you don't want in the export, add `# @suppress` anywhere inside the cell.
The cell's code block still appears in the markdown.

### Run the export

`marimo-md-export` is a CLI tool.
It takes two path-like arguments: the `.py` marimo notebook and the output path.
The output path can be left out if the notebook declares one (see [Output path](#output-path)).

```sh
marimo-md-export notebook.py output.md
```

!!! warning "Existing files are overwritten by default."

    To ensure fully non-interactive operation, `--force` is always passed to `marimo export`, suppressing file-overwrite prompts.

Run `marimo-md-export --help`, or see the [CLI reference](cli.md), for all available options.

## Integrating with documentation sites

`marimo-md-export` is designed to produce markdown pages for static site generators like [mkdocs](https://www.mkdocs.org/) or [zensical](https://zensical.org/).

My suggestion is to add an extra build step that converts your notebook(s) before building the site (and to gitignore the outputs).

For example, as a [just](https://github.com/casey/just) recipe:

```just
docs:
  marimo-md-export examples/notebook.py
  zensical build
```

This runs `marimo-md-export` to produce a markdown page (with cell outputs injected) and its assets directory, then builds the site.
The page is written to `docs/example.md`, the path the example notebook declares in its script block (see [Output path](#output-path)).

### Output path

A notebook can declare where its page goes, with `output` in a `[tool.marimo-md-export]` table in its [PEP 723](https://peps.python.org/pep-0723/) script block:

```python
# /// script
# requires-python = ">=3.13"
# dependencies = ["marimo"]
#
# [tool.marimo-md-export]
# output = "docs/recipes/pipeline-101.md"
# ///
```

Then `marimo-md-export recipes/pipeline_101/demo.py` writes `docs/recipes/pipeline-101.md`.
This keeps where a page appears in the docs independent of where its notebook lives, and lets a build script export every notebook with the same command.

- The path is resolved against the working directory, exactly as if it had been passed on the command line.
- An output path passed on the command line takes precedence.
- If neither is given, the command fails with an error.

### Export options

Options that depend on the notebook rather than on the machine running the export can be set in the same table:

```python
# /// script
# requires-python = ">=3.13"
# dependencies = ["marimo"]
#
# [tool.marimo-md-export]
# output = "docs/recipes/pipeline-101.md"
# assets-dir = "pipeline-101"
# overflow = "scroll"
# timeout = 600
# marimo-args = ["--samples", "1000"]
# ///
```

| Key | Command-line option | Value |
|---|---|---|
| `assets-dir` | `--assets-dir` | A path, resolved against the output file's directory |
| `overflow` | `--overflow` | `"wrap"` or `"scroll"` |
| `timeout` | `--timeout` | A positive number of seconds |
| `marimo-args` | `--marimo-args` | A list of strings, forwarded to the notebook |

An option passed on the command line takes precedence; pass `--timeout 0` or `--marimo-args ""` to clear a value set in the script block.
Any other key in the table is an error, so a misspelt option fails the export instead of being ignored.

### Cells that raise

By default, a cell that raises an exception fails the export: the command exits 1 and writes nothing.
This stops a broken notebook from quietly publishing a traceback.

To show error output on purpose, mark the cell that raises with `# @raises`, optionally naming the exception:

```python
@app.cell
def _():
    # @raises ValueError
    raise ValueError("bad input")
```

The traceback is then rendered as the cell's output.
The marker is strict: the export also fails if a marked cell does not raise, or raises a different exception than the one named.
Cells that depend on one that raised report an error of their own, so they fail the export unless marked too; a cell that raises on purpose is best kept to defining nothing.
Like the other markers, `# @raises` stays in the code shown on the page.

## Front matter

The exported page starts with the YAML front matter that `marimo export md` writes, such as `title` (from `app_title`) and `marimo-version`.
To add more, for example an `icon`, `description`, `tags` or `hide: [toc]` for mkdocs-material or zensical, put a `[tool.marimo-md-export.frontmatter]` table in the notebook's PEP 723 script block:

```python
# /// script
# requires-python = ">=3.13"
# dependencies = ["marimo"]
#
# [tool.marimo-md-export.frontmatter]
# icon = "lucide/square-terminal"
# hide = ["toc"]
# ///
```

Its keys are merged into the front matter, and override any key marimo writes, such as `title`:

```yaml
---
title: Example notebook
marimo-version: 0.26.0
icon: lucide/square-terminal
hide:
- toc
---
```

The script block itself is not copied into the page.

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


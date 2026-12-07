---
title: Reference
---

::: mkdocs-typer2
    :module: marimo_md_export.cli
    :name: marimo-md-export

## Script block options

A notebook can set some options in a `[tool.marimo-md-export]` table in its [PEP 723](https://peps.python.org/pep-0723/) script block:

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
#
# [tool.marimo-md-export.frontmatter]
# icon = "lucide/square-terminal"
# hide = ["toc"]
# ///
```

| Key | Command-line equivalent | Value |
|---|---|---|
| `output` | `OUTPUT` argument | A path, resolved against the working directory |
| `assets-dir` | `--assets-dir` | A path, resolved against the output file's directory |
| `overflow` | `--overflow` | `"wrap"` or `"scroll"` |
| `timeout` | `--timeout` | A positive number of seconds |
| `marimo-args` | `--marimo-args` | A list of strings, forwarded to the notebook |
| `frontmatter` | none | A table of keys to add to the page's front matter |

A value passed on the command line takes precedence.
Pass `--timeout 0` or `--marimo-args ""` to clear a value set in the script block.
Any other key in the table is an error.
If `output` is not set and no `OUTPUT` argument is given, the export fails.

### Front matter

The exported page starts with the YAML front matter that `marimo export md` writes, such as `title` (from `app_title`) and `marimo-version`.
The keys in `[tool.marimo-md-export.frontmatter]` are merged into it, overriding any key marimo writes.
The example above gives:

```yaml
---
title: Example notebook
marimo-version: 0.26.0
icon: lucide/square-terminal
hide:
- toc
---
```

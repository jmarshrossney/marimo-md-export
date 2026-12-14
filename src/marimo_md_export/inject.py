"""Inject the outputs parsed from the HTML export into the markdown export."""

import re

from bs4 import BeautifulSoup

from .models import Cell, ExtractedOutput
from .parse_html import split_tabs

_PRE_STYLE_WRAP = "white-space: pre-wrap; overflow-wrap: break-word;"
_PRE_STYLE_SCROLL = "white-space: pre; overflow-x: auto;"

_PRE_STYLE_RE = re.compile(r"<pre\b([^>]*)>")


def _inject_pre_style(html: str, style: str) -> str:
    """Add a style attribute to every <pre> tag in *html*."""
    return _PRE_STYLE_RE.sub(
        lambda m: f'<pre{m.group(1)} style="{style}">',
        html,
    )


def _table_to_gfm(html: str) -> str | None:
    """Convert a plain HTML <table> to GFM markdown, or return None on failure."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table")
    if table is None:
        return None

    # NOTE: BeautifulSoup 4.15.0's find() overloads have a typing bug: the
    # overload for `find(attrs=dict(...))` is missing a default for `name`,
    # so pyright resolves to the `find(name=None, attrs=None)` overload
    # instead. Remove `# pyright: ignore` once the stubs are fixed upstream.
    if table.find(attrs={"colspan": True}) or table.find(attrs={"rowspan": True}):  # pyright: ignore[reportArgumentType]
        return None

    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [td.get_text(strip=True) for td in tr.find_all(["th", "td"])]
        rows.append(cells)

    if not rows:
        return None

    ncols = len(rows[0])
    if any(len(row) != ncols for row in rows):
        return None

    # pandas writes a named index as a second <thead> row holding only the
    # index name, so every <thead> row is header, merged column by column.
    thead = table.find("thead")
    n_head = len(thead.find_all("tr")) if thead is not None else 0
    n_head = max(n_head, 1)
    header = [
        next((row[i] for row in reversed(rows[:n_head]) if row[i]), "")
        for i in range(ncols)
    ]
    body = rows[n_head:]

    # Drop columns that carry no information in a static table: a default
    # pandas RangeIndex (empty header, 0..n-1) and marimo's internal
    # `_marimo_row_id`. An unnamed index holding labels is kept.
    range_index = [str(i) for i in range(len(body))]

    def _noise(i: int) -> bool:
        if header[i] == "_marimo_row_id":
            return True
        column = [row[i] for row in body]
        return not header[i] and (column == range_index or not any(column))

    drop = {i for i in range(ncols) if _noise(i)}
    if drop and len(drop) < ncols:
        header = [c for i, c in enumerate(header) if i not in drop]
        body = [[c for i, c in enumerate(row) if i not in drop] for row in body]
        ncols = len(header)

    sep = ["---"] * ncols

    def _row(cells: list[str]) -> str:
        escaped = [c.replace("|", "\\|") for c in cells]
        return "| " + " | ".join(escaped) + " |"

    lines = [_row(header), _row(sep), *(_row(r) for r in body)]
    return "\n".join(lines)


def _escape_brackets(text: str) -> str:
    return text.replace("[", "&#91;").replace("]", "&#93;")


def _escape_brackets_in_pre(html: str) -> str:
    return re.sub(
        r"(<pre[^>]*>)(.*?)(</pre>)",
        lambda m: m.group(1) + _escape_brackets(m.group(2)) + m.group(3),
        html,
        flags=re.DOTALL,
    )


def _escape_brackets_in_html(html: str) -> str:
    return re.sub(
        r">([^<]+)<",
        lambda m: ">" + _escape_brackets(m.group(1)) + "<",
        html,
        flags=re.DOTALL,
    )


def _format_body(output_type: str, html: str, pre_style: str) -> str:
    if output_type == "table":
        gfm = _table_to_gfm(html)
        if gfm is not None:
            return gfm
    elif output_type == "tabs":
        return _format_tabs(html, pre_style)
    elif output_type in ("html", "figure", "markdown"):
        # A "markdown" output reaching here is not from a mo.md() cell --
        # e.g. a UI element whose no-JS fallback is markup. Treat it as the
        # HTML it effectively is.
        return _escape_brackets_in_html(html)
    return _escape_brackets_in_pre(_inject_pre_style(html, pre_style))


def _format_tabs(html: str, pre_style: str) -> str:
    """Write ``mo.ui.tabs`` as ``pymdownx.blocks.tab`` blocks, one per tab.

    The first tab starts a new set, so two tab outputs in a row stay apart.
    """
    blocks = []
    for i, (label, pane) in enumerate(split_tabs(html)):
        head = f"/// tab | {label}" + ("\n    new: true" if i == 0 else "")
        body = _format_body(*pane, pre_style) if pane else ""
        blocks.append(f"{head}\n\n{body}\n\n///")
    return "\n\n".join(blocks)


def _format_output(
    output: ExtractedOutput, pre_style: str, is_mo_md: bool = False
) -> str:
    comment = f"<!-- @output:{output.cell_id} -->"

    if (
        is_mo_md
        and output.output_type == "markdown"
        and not (output.console_html or output.stderr_html or output.media_html)
    ):
        # Already markdown: emit it untouched. Escaping brackets here would
        # break links and mermaid node labels, and a <pre> wrapper would
        # defeat the point.
        return comment + "\n\n" + output.raw_html

    parts = []
    if output.console_html:
        parts.append(
            _escape_brackets_in_pre(_inject_pre_style(output.console_html, pre_style))
        )
    if output.stderr_html:
        parts.append(
            _escape_brackets_in_pre(_inject_pre_style(output.stderr_html, pre_style))
        )
    if output.media_html:
        parts.append(_escape_brackets_in_pre(output.media_html))
    if output.raw_html:
        parts.append(_format_body(output.output_type, output.raw_html, pre_style))

    return comment + "\n\n" + "\n\n".join(parts)


def inject_outputs(
    md: str,
    cells: list[Cell],
    outputs: dict[str, ExtractedOutput],
    default_pre_style: str = _PRE_STYLE_WRAP,
) -> tuple[str, list[str]]:
    """Inject rendered outputs into the markdown after each code block.

    cells should come from collect_cells(md).  outputs maps
    source_hash → ExtractedOutput.  Cell IDs from the HTML export are used
    as labels in the output anchor comments.

    default_pre_style is applied to all cells unless overridden by a
    cell-level overflow marker (# @scroll / # @wrap).

    Returns (result_markdown, warnings) where warnings is a list of
    human-readable messages.
    """
    result = md
    warnings: list[str] = []
    for cell in cells:
        if cell.suppressed:
            if cell.hide_code:
                result = result.replace(cell.block_text, "", 1)
            continue

        matched = outputs.get(cell.source_hash)
        if matched is None:
            if cell.hide_code:
                # No output matched: the cell either genuinely produces none
                # (e.g. an imports/assignment cell — the common case) or its
                # hash somehow failed to match. Indistinguishable here. A
                # hidden cell with no code and no output is nothing to show, so
                # remove it.
                result = result.replace(cell.block_text, "", 1)
            continue

        pre_style = (
            _PRE_STYLE_SCROLL
            if cell.overflow == "scroll"
            else _PRE_STYLE_WRAP
            if cell.overflow == "wrap"
            else default_pre_style
        )
        formatted = _format_output(matched, pre_style, is_mo_md=cell.is_mo_md)
        if cell.hide_code:
            result = result.replace(cell.block_text, formatted, 1)
        else:
            result = result.replace(
                cell.block_text, cell.block_text + "\n\n" + formatted, 1
            )

    # Collapse blank-line residue left by removed blocks. Injected output is
    # separated by exactly "\n\n", so this never merges distinct blocks.
    result = re.sub(r"\n{3,}", "\n\n", result)

    return result, warnings

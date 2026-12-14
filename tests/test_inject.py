import json
from pathlib import Path

from marimo_md_export.inject import (
    _PRE_STYLE_SCROLL,
    _PRE_STYLE_WRAP,
    _inject_pre_style,
    inject_outputs,
)
from marimo_md_export.models import ExtractedOutput
from marimo_md_export.parse_html import extract_outputs
from marimo_md_export.parse_md import collect_cells


def _block(source: str) -> str:
    return f"```python {{.marimo}}\n{source}\n```"


def _hidden_block(source: str) -> str:
    return f'```python {{.marimo hide_code="true"}}\n{source}\n```'


def _md_with_block(source: str) -> str:
    return _block(source) + "\n\nsome other text"


def _figure_output(cell_id: str) -> ExtractedOutput:
    return ExtractedOutput(
        raw_html='<img src="data:image/png;base64,abc123" alt="figure">',
        output_type="figure",
        cell_id=cell_id,
    )


def _table_output(cell_id: str, html: str) -> ExtractedOutput:
    return ExtractedOutput(raw_html=html, output_type="table", cell_id=cell_id)


def _text_output(cell_id: str) -> ExtractedOutput:
    return ExtractedOutput(
        raw_html="<pre>hello</pre>", output_type="text", cell_id=cell_id
    )


def _build_outputs(md: str, overrides: dict | None = None) -> dict:
    cells = collect_cells(md)
    outputs = {}
    for idx, cell in enumerate(cells):
        cell_id = chr(ord("a") + idx) * 3  # "aaa", "bbb", ...
        outputs[cell.source_hash] = _figure_output(cell_id)
    if overrides:
        outputs.update(overrides)
    return outputs


def _inject(md: str, outputs: dict) -> tuple[str, list[str]]:
    return inject_outputs(md, collect_cells(md), outputs)


# ---------------------------------------------------------------------------


def test_figure_injected_after_block():
    source = "fig"
    md = _md_with_block(source)
    outputs = _build_outputs(md)
    result, warnings = _inject(md, outputs)
    block = _block(source)
    assert block in result
    img_pos = result.index('<img src="data:image/png')
    block_end = result.index(block) + len(block)
    assert img_pos > block_end
    assert warnings == []


def test_table_converted_to_gfm():
    source = "df"
    md = _md_with_block(source)
    cells = collect_cells(md)
    simple_table = (
        "<table><thead><tr><th>A</th><th>B</th></tr></thead>"
        "<tbody><tr><td>1</td><td>2</td></tr></tbody></table>"
    )
    outputs = {cells[0].source_hash: _table_output("aaa", simple_table)}
    result, warnings = _inject(md, outputs)
    assert "| A | B |" in result
    assert "| 1 | 2 |" in result
    assert warnings == []


def test_table_falls_back_to_html():
    source = "df"
    md = _md_with_block(source)
    cells = collect_cells(md)
    merged_table = (
        "<table><thead><tr><th colspan='2'>Header</th></tr></thead>"
        "<tbody><tr><td>a</td><td>b</td></tr></tbody></table>"
    )
    outputs = {cells[0].source_hash: _table_output("aaa", merged_table)}
    result, _warnings = _inject(md, outputs)
    assert "<table" in result


def test_table_falls_back_to_html_on_uneven_rows():
    source = "df"
    md = _md_with_block(source)
    cells = collect_cells(md)
    uneven_table = (
        "<table><thead><tr><th>A</th><th>B</th></tr></thead>"
        "<tbody><tr><td>1</td></tr></tbody></table>"
    )
    outputs = {cells[0].source_hash: _table_output("aaa", uneven_table)}
    result, _warnings = _inject(md, outputs)
    assert "<table" in result


def test_cell_without_output_unchanged():
    source = "x = 1"
    md = _md_with_block(source)
    result, warnings = _inject(md, {})
    assert _block(source) in result
    block_end_idx = result.index(_block(source)) + len(_block(source))
    tail = result[block_end_idx:]
    assert "<!-- @output:" not in tail
    assert warnings == []


def test_suppressed_cell_skipped():
    source = "# @suppress\nfig"
    md = _md_with_block(source)
    outputs = _build_outputs(md)
    result, warnings = _inject(md, outputs)
    assert _block(source) in result
    assert "<!-- @output:" not in result
    assert warnings == []


def test_hide_code_with_output_drops_fence():
    source = "mo.md(f'answer {x}')"
    md = _hidden_block(source) + "\n\nsome other text"
    cells = collect_cells(md)
    outputs = {cells[0].source_hash: _figure_output("aaa")}
    result, warnings = inject_outputs(md, cells, outputs)
    assert _hidden_block(source) not in result
    assert "```python" not in result
    assert "<!-- @output:aaa -->" in result
    assert '<img src="data:image/png' in result
    assert warnings == []


def test_hide_code_wide_fence_replaced_by_output():
    # A cell whose source embeds a fenced code block is exported with a 4-tick
    # outer fence (issue #23). Collection + injection must round-trip: the block
    # is replaced by its output rather than deleted for want of a hash match.
    source = 'mo.md(rf"""\n```python\n{code}\n```\n""")'
    md = f'before\n\n````python {{.marimo hide_code="true"}}\n{source}\n````\n\nafter'
    cells = collect_cells(md)
    outputs = {cells[0].source_hash: _figure_output("aaa")}
    result, warnings = inject_outputs(md, cells, outputs)
    assert "````python" not in result
    assert "<!-- @output:aaa -->" in result
    assert '<img src="data:image/png' in result
    assert "before" in result
    assert "after" in result
    assert warnings == []


def test_hide_code_without_output_removed_silently():
    source = "import marimo as mo"
    md = "before\n\n" + _hidden_block(source) + "\n\nafter"
    cells = collect_cells(md)
    result, warnings = inject_outputs(md, cells, {})
    assert _hidden_block(source) not in result
    assert "```python" not in result
    assert "before" in result
    assert "after" in result
    assert warnings == []


def test_hide_code_and_suppress_removed_entirely():
    source = "# @suppress\nmo.md(f'answer {x}')"
    md = "before\n\n" + _hidden_block(source) + "\n\nafter"
    cells = collect_cells(md)
    outputs = {cells[0].source_hash: _figure_output("aaa")}
    result, warnings = inject_outputs(md, cells, outputs)
    assert _hidden_block(source) not in result
    assert "```python" not in result
    assert "<!-- @output:" not in result
    assert warnings == []


def test_no_blank_line_residue_after_removal():
    md = (
        "before\n\n"
        + _hidden_block("import marimo as mo")
        + "\n\n"
        + _block("x = 1")
        + "\n\nafter"
    )
    cells = collect_cells(md)
    outputs = {cells[1].source_hash: _figure_output("bbb")}
    result, _ = inject_outputs(md, cells, outputs)
    assert "\n\n\n" not in result


def test_auto_label_from_cell_id():
    source = "fig"
    md = _md_with_block(source)
    cells = collect_cells(md)
    outputs = {cells[0].source_hash: _figure_output("xyz")}
    result, warnings = _inject(md, outputs)
    assert "<!-- @output:xyz -->" in result
    assert warnings == []


def test_output_comment_injected():
    source = "fig"
    md = _md_with_block(source)
    outputs = _build_outputs(md)
    result, warnings = _inject(md, outputs)
    assert "<!-- @output:aaa -->" in result
    assert warnings == []


def test_table_to_gfm_no_table():
    from marimo_md_export.inject import _table_to_gfm

    result = _table_to_gfm("<div>not a table</div>")
    assert result is None


def test_table_to_gfm_empty_table():
    from marimo_md_export.inject import _table_to_gfm

    result = _table_to_gfm("<table></table>")
    assert result is None


def test_table_to_gfm_uneven_rows():
    from marimo_md_export.inject import _table_to_gfm

    html = (
        "<table><thead><tr><th>A</th><th>B</th></tr></thead>"
        "<tbody><tr><td>only one</td></tr></tbody></table>"
    )
    result = _table_to_gfm(html)
    assert result is None


def test_table_to_gfm_pipe_escaped():
    from marimo_md_export.inject import _table_to_gfm

    html = (
        "<table><thead><tr><th>Expr</th><th>Result</th></tr></thead>"
        "<tbody><tr><td>a | b</td><td>x || y</td></tr></tbody></table>"
    )
    result = _table_to_gfm(html)
    assert result is not None
    assert r"\|" in result
    assert "| a \\| b |" in result


def test_error_output_rendered_as_pre():
    source = "1 / 0"
    md = _md_with_block(source)
    cells = collect_cells(md)
    error_output = ExtractedOutput(
        raw_html="<pre>ZeroDivisionError: division by zero</pre>",
        output_type="error",
        cell_id="err1",
    )
    outputs = {cells[0].source_hash: error_output}
    result, _warnings = _inject(md, outputs)
    assert '<pre style="' in result
    assert "ZeroDivisionError" in result
    assert '<div class="error">' not in result


def test_stderr_injected_after_stdout():
    source = "print('out')\nprint('err', file=sys.stderr)"
    md = _md_with_block(source)
    cells = collect_cells(md)
    output = ExtractedOutput(
        raw_html="",
        output_type="unknown",
        cell_id="aaa",
        console_html="<pre>out\n</pre>",
        stderr_html='<pre class="stderr">err\n</pre>',
    )
    outputs = {cells[0].source_hash: output}
    result, _warnings = _inject(md, outputs)
    assert _PRE_STYLE_WRAP in result
    assert '<pre class="stderr" style="' in result
    assert result.index("out\n") < result.index("err\n")


def test_default_style_is_wrap():
    source = "x = 1"
    md = _md_with_block(source)
    cells = collect_cells(md)
    output = ExtractedOutput(
        raw_html="<pre>hello</pre>", output_type="text", cell_id="aaa"
    )
    outputs = {cells[0].source_hash: output}
    result, _ = inject_outputs(md, cells, outputs)
    assert _PRE_STYLE_WRAP in result


def test_scroll_marker_overrides_default():
    source = "# @scroll\nx = 1"
    md = _md_with_block(source)
    cells = collect_cells(md)
    output = ExtractedOutput(
        raw_html="<pre>hello</pre>", output_type="text", cell_id="aaa"
    )
    outputs = {cells[0].source_hash: output}
    result, _ = inject_outputs(md, cells, outputs)
    assert _PRE_STYLE_SCROLL in result
    assert _PRE_STYLE_WRAP not in result


def test_wrap_marker_overrides_scroll_default():
    source = "# @wrap\nx = 1"
    md = _md_with_block(source)
    cells = collect_cells(md)
    output = ExtractedOutput(
        raw_html="<pre>hello</pre>", output_type="text", cell_id="aaa"
    )
    outputs = {cells[0].source_hash: output}
    result, _ = inject_outputs(md, cells, outputs, default_pre_style=_PRE_STYLE_SCROLL)
    assert _PRE_STYLE_WRAP in result
    assert _PRE_STYLE_SCROLL not in result


def test_inject_pre_style_preserves_class():
    html = '<pre class="stderr">text</pre>'
    result = _inject_pre_style(html, "some-style")
    assert '<pre class="stderr" style="some-style">' in result


def test_inject_pre_style_multiple_pres():
    html = "<pre>one</pre>\n<pre>two</pre>"
    result = _inject_pre_style(html, "my-style")
    assert result.count('style="my-style"') == 2


def test_multiple_cells_different_overflow():
    md = _block("# @scroll\na") + "\n\n" + _block("# @wrap\nb") + "\n\n" + _block("c")
    cells = collect_cells(md)
    outputs = {
        c.source_hash: ExtractedOutput(
            raw_html="<pre>out</pre>", output_type="text", cell_id=c.source_hash[:3]
        )
        for c in cells
    }
    result, _ = inject_outputs(md, cells, outputs, default_pre_style=_PRE_STYLE_WRAP)
    scroll_count = result.count(_PRE_STYLE_SCROLL)
    wrap_count = result.count(_PRE_STYLE_WRAP)
    assert scroll_count == 1
    assert wrap_count == 2


def test_svg_html_output_escapes_brackets():
    source = "svg_plot"
    md = _md_with_block(source)
    cells = collect_cells(md)
    svg_with_brackets = (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        "<text text-anchor=\"start\">['col_a', 'col_b']</text>"
        "</svg>"
    )
    output = ExtractedOutput(
        raw_html=svg_with_brackets, output_type="html", cell_id="aaa"
    )
    outputs = {cells[0].source_hash: output}
    result, _ = inject_outputs(md, cells, outputs)
    assert "&#91;" in result
    assert "&#93;" in result
    assert "<svg" in result
    assert 'text-anchor="start"' in result


def test_figure_output_escapes_brackets():
    source = "fig"
    md = _md_with_block(source)
    cells = collect_cells(md)
    img_with_figcaption = (
        "<figure>"
        '<img src="data:image/png;base64,abc" alt="plot">'
        "<figcaption>Results: [accuracy, loss]</figcaption>"
        "</figure>"
    )
    output = ExtractedOutput(
        raw_html=img_with_figcaption, output_type="figure", cell_id="aaa"
    )
    outputs = {cells[0].source_hash: output}
    result, _ = inject_outputs(md, cells, outputs)
    assert "&#91;" in result
    assert "&#93;" in result
    assert "<figcaption>Results: " in result
    assert '<img src="data:image/png;base64,abc"' in result


def _markdown_output(cell_id: str, text: str) -> ExtractedOutput:
    return ExtractedOutput(raw_html=text, output_type="markdown", cell_id=cell_id)


def test_mo_md_output_injected_verbatim():
    source = 'mo.md(f"""# Heading {x}""")'
    md = _md_with_block(source)
    cells = collect_cells(md)
    outputs = {cells[0].source_hash: _markdown_output("aaa", "# Heading 42")}
    result, _ = inject_outputs(md, cells, outputs)
    assert "# Heading 42" in result
    assert "<pre" not in result
    assert "<span" not in result


def test_mo_md_verbatim_preserves_brackets():
    """Links and mermaid node labels must not be bracket-escaped."""
    source = 'mo.md(f"""see {ref}""")'
    md = _md_with_block(source)
    cells = collect_cells(md)
    text = "[docs](https://example.com)\n\n```mermaid\ngraph TD\n  A[Start]\n```"
    outputs = {cells[0].source_hash: _markdown_output("aaa", text)}
    result, _ = inject_outputs(md, cells, outputs)
    assert "[docs](https://example.com)" in result
    assert "A[Start]" in result
    assert "&#91;" not in result


def test_non_mo_md_markdown_output_is_escaped():
    """A markdown-typed output from a non-mo.md cell is treated as HTML."""
    source = "mo.ui.slider(1, 10)"
    md = _md_with_block(source)
    cells = collect_cells(md)
    assert cells[0].is_mo_md is False
    outputs = {cells[0].source_hash: _markdown_output("aaa", "<b>[x]</b>")}
    result, _ = inject_outputs(md, cells, outputs)
    assert "&#91;x&#93;" in result


def test_mo_md_with_console_output_not_verbatim():
    """stdout still needs its <pre> wrapper, so the fast path must not fire."""
    source = 'mo.md(f"""hi {x}""")'
    md = _md_with_block(source)
    cells = collect_cells(md)
    out = _markdown_output("aaa", "hi 1")
    out.console_html = "<pre>noise</pre>"
    result, _ = inject_outputs(md, cells, {cells[0].source_hash: out})
    assert "<pre" in result
    assert "hi 1" in result


def test_table_to_gfm_drops_noise_columns():
    """pandas writes its index with an empty header; marimo's no-JS table
    fallback adds an internal _marimo_row_id. Neither belongs in the export."""
    from marimo_md_export.inject import _table_to_gfm

    html = (
        "<table><thead><tr><th></th><th>_marimo_row_id</th><th>a</th></tr></thead>"
        "<tbody><tr><td>0</td><td>0</td><td>1</td></tr></tbody></table>"
    )
    assert _table_to_gfm(html) == "| a |\n| --- |\n| 1 |"


def test_table_to_gfm_keeps_all_blank_headers():
    """A table with no usable headers keeps its columns rather than vanishing."""
    from marimo_md_export.inject import _table_to_gfm

    html = (
        "<table><thead><tr><th></th><th></th></tr></thead>"
        "<tbody><tr><td>1</td><td>2</td></tr></tbody></table>"
    )
    assert _table_to_gfm(html) == "|  |  |\n| --- | --- |\n| 1 | 2 |"


# Captured from marimo 0.26 / pandas 3.1 with MARIMO_NO_JS=true, for
# pd.DataFrame({"a": [1.5, 2.5, 3.5], "b": [10, 20, 30]}, index=...).
_DF_NAMED_INDEX = (
    '<table border="1" class="dataframe"><thead><tr style="text-align: right;">'
    "<th></th><th>a</th><th>b</th></tr><tr><th>site</th><th></th><th></th></tr>"
    "</thead><tbody><tr><th>x</th><td>1.5</td><td>10</td></tr><tr><th>y</th>"
    "<td>2.5</td><td>20</td></tr><tr><th>z</th><td>3.5</td><td>30</td></tr>"
    "</tbody></table>"
)
_DF_UNNAMED_INDEX = (
    '<table border="1" class="dataframe"><thead><tr style="text-align: right;">'
    "<th></th><th>a</th><th>b</th></tr></thead><tbody><tr><th>x</th><td>1.5</td>"
    "<td>10</td></tr><tr><th>y</th><td>2.5</td><td>20</td></tr><tr><th>z</th>"
    "<td>3.5</td><td>30</td></tr></tbody></table>"
)
_DF_RANGE_INDEX = (
    '<table border="1" class="dataframe"><thead><tr style="text-align: right;">'
    "<th></th><th>site</th><th>a</th><th>b</th></tr></thead><tbody><tr><th>0</th>"
    "<td>x</td><td>1.5</td><td>10</td></tr><tr><th>1</th><td>y</td><td>2.5</td>"
    "<td>20</td></tr><tr><th>2</th><td>z</td><td>3.5</td><td>30</td></tr>"
    "</tbody></table>"
)
_DF_EXPECTED = (
    "| site | a | b |\n| --- | --- | --- |\n"
    "| x | 1.5 | 10 |\n| y | 2.5 | 20 |\n| z | 3.5 | 30 |"
)


def test_table_to_gfm_named_index_becomes_column():
    from marimo_md_export.inject import _table_to_gfm

    assert _table_to_gfm(_DF_NAMED_INDEX) == _DF_EXPECTED


def test_table_to_gfm_unnamed_index_labels_kept():
    from marimo_md_export.inject import _table_to_gfm

    assert _table_to_gfm(_DF_UNNAMED_INDEX) == _DF_EXPECTED.replace("site", "")


def test_table_to_gfm_range_index_dropped():
    from marimo_md_export.inject import _table_to_gfm

    assert _table_to_gfm(_DF_RANGE_INDEX) == _DF_EXPECTED


def _tabs_output(name: str) -> ExtractedOutput:
    """Extract a tabs cell captured from marimo; see tests/fixtures/tabs.json."""
    path = Path(__file__).parent / "fixtures" / "tabs.json"
    cell = json.loads(path.read_text())[name]
    html = json.dumps({"session": {"cells": [cell]}}).encode()
    return extract_outputs(html)[cell["code_hash"]]


def _inject_one(output: ExtractedOutput) -> str:
    md = _block("tabs")
    cells = collect_cells(md)
    result, _ = inject_outputs(md, cells, {cells[0].source_hash: output})
    return result


def test_tabs_become_tab_blocks():
    result = _inject_one(_tabs_output("dataframe_markdown_html"))
    body = result.split("-->\n\n", 1)[1]
    assert body == (
        "/// tab | Table\n"
        "    new: true\n\n"
        "| a | b |\n| --- | --- |\n| 1 | 3 |\n| 2 | 4 |\n\n"
        "///\n\n"
        "/// tab | Prose\n\n"
        '<span class="markdown prose dark:prose-invert contents">'
        '<span class="paragraph"><strong>bold</strong> and a '
        '<a href="https://example.com" rel="noopener noreferrer" target="_blank">'
        "link</a></span></span>\n\n"
        "///\n\n"
        "/// tab | Nested\n\n"
        '<div class="x"><p>inner <em>html</em></p><ul><li>one</li></ul></div>\n\n'
        "///"
    )


def test_nested_tabs_start_their_own_set():
    result = _inject_one(_tabs_output("figure_value_nested"))
    assert result.count("    new: true") == 2
    assert "/// tab | Inner\n\n/// tab | A\n    new: true\n\n" in result
    assert result.endswith("</span>\n\n///\n\n///"), "inner set, then outer tab"
    assert "![png]" not in result, "figures are externalised later, by figures.py"
    assert '<img src="data:image/png;base64,' in result


def test_tab_label_brackets_kept():
    result = _inject_one(_tabs_output("figure_value_nested"))
    assert "/// tab | B [x]\n" in result

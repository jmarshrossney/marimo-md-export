"""Unit tests for parse_html using fixture HTML strings.

Fixtures mimic the structure produced by marimo 0.23.3 without requiring
marimo to be installed or run. The payload shapes here were captured from a
real ``marimo export html`` run; see ``_marimo_attr`` for the one convention
that is easy to get wrong.
"""

import hashlib
import json
import sys
from html import escape
from pathlib import Path

import pytest

from marimo_md_export.models import Cell
from marimo_md_export.parse_html import _img, check_errors, extract_outputs, split_tabs


def _marimo_attr(value: str) -> str:
    """Escape an attribute value the way marimo does when it writes a payload.

    marimo stores a text/html output as raw markup and escapes only what has
    to be escaped to survive inside a single-quoted attribute: `"` becomes
    `&quot;`, `'` becomes `&#x27;`, `&` becomes `&amp;` and a backslash
    becomes `&#92;`. The payload as a whole is never escaped, so a fixture
    that runs escape() over the finished markup is testing a shape marimo
    does not produce.
    """
    return escape(value, quote=True).replace("\\", "&#92;")


def _md5(s: str) -> str:
    return hashlib.md5(s.encode("utf-8"), usedforsecurity=False).hexdigest()


def _make_html(cells: list[dict]) -> bytes:
    """Build a minimal marimo-like HTML with session.cells embedded as JSON."""
    cells_json = json.dumps(cells)
    script = f"""
    Object.defineProperty(window, "__MARIMO_MOUNT_CONFIG__", {{
        value: Object.freeze({{
            "session": {{"cells": {cells_json}}}
        }})
    }});
    """
    html = f"""<!DOCTYPE html><html><head></head><body>
    <script data-marimo="true">{script}</script>
    </body></html>"""
    return html.encode("utf-8")


_PNG_DATA = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def _figure_cell_dict(code: str) -> dict:
    """Build a figure cell where mimebundle is already a dict (new marimo format)."""
    bundle = {"image/png": _PNG_DATA}
    return {
        "code_hash": _md5(code.strip()),
        "id": "aaa",
        "console": [],
        "outputs": [
            {"type": "data", "data": {"application/vnd.marimo+mimebundle": bundle}}
        ],
    }


def _figure_cell(code: str) -> dict:
    bundle = json.dumps({"image/png": _PNG_DATA})
    return {
        "code_hash": _md5(code.strip()),
        "id": "aaa",
        "console": [],
        "outputs": [
            {"type": "data", "data": {"application/vnd.marimo+mimebundle": bundle}}
        ],
    }


def _text_cell(code: str, text: str) -> dict:
    return {
        "code_hash": _md5(code.strip()),
        "id": "ccc",
        "console": [],
        "outputs": [{"type": "data", "data": {"text/plain": text}}],
    }


def _data_cell(code: str, mime_type: str, value: str) -> dict:
    return {
        "code_hash": _md5(code.strip()),
        "id": "zzz",
        "console": [],
        "outputs": [{"type": "data", "data": {mime_type: value}}],
    }


def _json_cell(code: str, obj: object) -> dict:
    return {
        "code_hash": _md5(code.strip()),
        "id": "eee",
        "console": [],
        "outputs": [{"type": "data", "data": {"application/json": json.dumps(obj)}}],
    }


def _html_cell(code: str, html_value: str) -> dict:
    """A cell whose text/html is stored verbatim, which is what marimo emits."""
    return {
        "code_hash": _md5(code.strip()),
        "id": "hhh",
        "console": [],
        "outputs": [{"type": "data", "data": {"text/html": html_value}}],
    }


def _console_cell(code: str, stdout: str, outputs: list | None = None) -> dict:
    return {
        "code_hash": _md5(code.strip()),
        "id": "ddd",
        "console": [{"name": "stdout", "text": stdout}],
        "outputs": outputs or [],
    }


# ---------------------------------------------------------------------------


def test_figure_extraction():
    code = "fig"
    html = _make_html([_figure_cell(code)])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert _PNG_DATA in out.raw_html


def test_figure_extraction_dict_mimebundle():
    code = "fig_dict"
    html = _make_html([_figure_cell_dict(code)])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert _PNG_DATA in out.raw_html


def test_text_extraction():
    code = "print('hi')"
    html = _make_html([_text_cell(code, "hello")])
    results = extract_outputs(html)
    assert len(results) == 1
    assert results[_md5(code.strip())].output_type == "text"


def test_string_newlines_converted():
    code = "greeting"
    # text/plain value is a Python string repr with escape sequences
    html = _make_html([_text_cell(code, "'hello\\nworld'")])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "text"
    # The \\n should be converted to an actual newline
    assert "hello\nworld" in out.raw_html
    assert "\\n" not in out.raw_html


def test_string_repr_not_converted_on_error():
    code = "bad_string"
    # Invalid string repr that can't be literal_eval'd — should fall back to raw
    html = _make_html([_text_cell(code, "'unterminated")])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "text"
    # Single quote is HTML-escaped to &#x27;
    assert "unterminated" in out.raw_html


def test_string_via_text_html_newlines_converted():
    code = "greeting"
    # Marimo sends strings as text/html in a <pre> tag with literal \n
    html_value = "<pre class='text-xs'>'Line one\\nLine two\\nLine three'</pre>"
    html = _make_html([_html_cell(code, html_value)])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "text"
    # The \\n should be converted to actual newlines
    assert "Line one\nLine two\nLine three" in out.raw_html
    assert "\\n" not in out.raw_html


def test_string_via_text_html_fallback_on_invalid():
    code = "bad_string"
    # Invalid string repr — treated as text since it's inside <pre>
    html_value = "<pre class='text-xs'>'unterminated</pre>"
    html = _make_html([_html_cell(code, html_value)])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "text"
    assert "unterminated" in out.raw_html


def test_multiple_cells():
    code1 = "fig1"
    code2 = "fig2"
    html = _make_html([_figure_cell(code1), _figure_cell(code2)])
    results = extract_outputs(html)
    assert len(results) == 2


def test_no_output_cell_skipped():
    code = "x = 1"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "zzz",
        "console": [],
        "outputs": [{"type": "data", "data": {"text/plain": ""}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert results == {}


def test_console_stdout_extracted():
    code = "print('hello')"
    html = _make_html([_console_cell(code, "hello\n")])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.console_html == "<pre>hello\n</pre>"
    assert out.raw_html == ""


def test_console_and_cell_output_combined():
    code = "print('hi')\nfig"
    bundle = json.dumps({"image/png": _PNG_DATA})
    cell = _console_cell(
        code,
        "hi\n",
        outputs=[
            {"type": "data", "data": {"application/vnd.marimo+mimebundle": bundle}}
        ],
    )
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.console_html == "<pre>hi\n</pre>"
    assert out.output_type == "figure"
    assert _PNG_DATA in out.raw_html


def test_stderr_captured():
    code = "import sys; print('bad', file=sys.stderr)"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "eee",
        "console": [{"name": "stderr", "text": "bad\n"}],
        "outputs": [],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert "bad" in out.stderr_html
    assert 'class="stderr"' in out.stderr_html


def test_stream_media_image():
    code = "print_image"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "mmm",
        "console": [
            {
                "type": "streamMedia",
                "name": "media",
                "data": _PNG_DATA,
                "mimetype": "image/png",
            }
        ],
        "outputs": [],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert _PNG_DATA in out.media_html
    assert "<img" in out.media_html
    assert out.raw_html == ""


def test_stream_media_with_stdout():
    code = "print('hi')\nprint_image"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "nnn",
        "console": [
            {
                "name": "stdout",
                "text": "hi\n",
                "type": "stream",
                "mimetype": "text/plain",
            },
            {
                "type": "streamMedia",
                "name": "media",
                "data": _PNG_DATA,
                "mimetype": "image/png",
            },
        ],
        "outputs": [],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.console_html == "<pre>hi\n</pre>"
    assert "<img" in out.media_html


def test_unsupported_vega_type():
    code = "altair_chart"
    cell = _data_cell(code, "application/vnd.vegalite.v5+json", '{"mark": "bar"}')
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "unsupported"
    assert "vegalite" in out.raw_html
    assert "<!--" in out.raw_html


def test_markdown_output():
    code = "mo_md_cell"
    cell = _data_cell(code, "text/markdown", "## heading")
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "markdown"
    assert out.raw_html == "## heading"


def test_markdown_output_yields_to_html():
    """text/html wins when both are present, so widget markup is not
    mistaken for markdown source."""
    code = "both_mimes"
    cell = _data_cell(code, "text/markdown", "## heading")
    cell["outputs"][0]["data"]["text/html"] = "<marimo-slider></marimo-slider>"
    html = _make_html([cell])
    out = extract_outputs(html)[_md5(code.strip())]
    assert out.output_type == "html"
    assert "marimo-slider" in out.raw_html


def test_latex_display_math():
    code = "latex_display"
    cell = _data_cell(code, "text/latex", r"\int_0^1 x^2 dx")
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "latex"
    assert "$$" in out.raw_html
    assert r"\int" in out.raw_html


def test_latex_already_delimited():
    code = "latex_delimited"
    cell = _data_cell(code, "text/latex", "$$E=mc^2$$")
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "latex"
    assert out.raw_html == "$$E=mc^2$$"


def test_latex_inline_delimited():
    code = "latex_inline"
    cell = _data_cell(code, "text/latex", "$x^2$")
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "latex"
    assert out.raw_html == "$x^2$"


def test_csv_output():
    code = "csv_out"
    csv_data = "name,age\nAlice,30\nBob,25"
    cell = _data_cell(code, "text/csv", csv_data)
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "csv"
    assert "Alice,30" in out.raw_html
    assert "<pre><code>" in out.raw_html


def test_marimo_mimebundle_json_decode_error():
    code = "fig"
    # Invalid JSON in marimo mimebundle
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "iii",
        "console": [],
        "outputs": [
            {
                "type": "data",
                "data": {"application/vnd.marimo+mimebundle": "invalid json"},
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    # Should not crash; bundle becomes {} and no figure is extracted
    assert results == {}


def test_generic_html_table():
    code = "df"
    # Stored verbatim, which is what marimo does: the entity belongs to the
    # cell content and has to survive to the output.
    html_val = "<table><tr><th>A</th></tr><tr><td>a &amp; b</td></tr></table>"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "jjj",
        "console": [],
        "outputs": [{"type": "data", "data": {"text/html": html_val}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "table"
    assert out.raw_html == html_val


def test_raw_html_keeps_escaped_quote_in_attribute():
    # Entities in a verbatim-stored output are the element's own escaping, not
    # a layer to strip: decoding &#x27; back to ' closes the single-quoted
    # attribute early and the rest of its value leaks out of the tag. marimo
    # renders a plotly figure as <marimo-plotly data-figure='{...}'>, so one
    # apostrophe in a chart title truncates the whole figure spec.
    code = "fig"
    html_value = '<div data-spec=\'{"title": "OS&#x27;s share"}\'>chart</div>'
    html = _make_html([_html_cell(code, html_value)])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "html"
    assert out.raw_html == html_value


def test_cells_json_decode_error():
    # Valid bracket structure but invalid JSON content (trailing comma)
    cells_json = '[{"code_hash": "abc",}]'
    script = f"""
    Object.defineProperty(window, "__MARIMO_MOUNT_CONFIG__", {{
        value: Object.freeze({{
            "session": {{"cells": {cells_json}}}
        }})
    }});
    """
    html_bytes = f"""<!DOCTYPE html><html><head></head><body>
    <script data-marimo="true">{script}</script>
    </body></html>""".encode()
    results = extract_outputs(html_bytes)
    assert results == {}


def test_brackets_inside_string_values():
    # A code_hash containing brackets — the old bracket-counting parser
    # would mis-parse this, but raw_decode handles it correctly.
    fake_hash = "ab[c]de"
    cell = {
        "code_hash": fake_hash,
        "id": "zzz",
        "console": [],
        "outputs": [{"type": "data", "data": {"text/plain": "hello"}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert fake_hash in results
    assert results[fake_hash].output_type == "text"


def test_brackets_in_output_data():
    code = "x"
    # Cell output data containing brackets inside a JSON string value,
    # e.g. a text/plain value like "arr[0]". The old bracket-counting
    # parser would break here.
    cell = _text_cell(code, "arr[0] = 42")
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    assert "arr[0]" in results[_md5(code.strip())].raw_html


def test_cell_id_extracted():
    code = "fig"
    html = _make_html([_figure_cell(code)])
    results = extract_outputs(html)
    assert len(results) == 1
    out = next(iter(results.values()))
    assert out.cell_id == "aaa"


def test_json_dict_extraction():
    code = "my_dict"
    html = _make_html([_json_cell(code, {"name": "Alice", "age": 30})])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "json"
    assert "<pre>" in out.raw_html
    assert "<code>" not in out.raw_html
    assert "name" in out.raw_html
    assert "Alice" in out.raw_html


def test_json_list_extraction():
    code = "my_list"
    html = _make_html([_json_cell(code, [1, 2, 3])])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "json"
    assert "<pre>" in out.raw_html
    assert "<code>" not in out.raw_html
    assert "1" in out.raw_html


def test_json_nested_extraction():
    code = "nested"
    obj = {"key": [1, {"inner": True}]}
    html = _make_html([_json_cell(code, obj)])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.output_type == "json"
    assert "inner" in out.raw_html
    assert "<code>" not in out.raw_html


def test_json_invalid_fallback():
    code = "bad_json"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "zzz",
        "console": [],
        "outputs": [
            {"type": "data", "data": {"application/json": "not valid json {["}}
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "json"
    assert "not valid json" in out.raw_html


def test_json_priority_over_html():
    code = "obj_with_both"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "zzz",
        "console": [],
        "outputs": [
            {
                "type": "data",
                "data": {
                    "application/json": json.dumps({"key": "val"}),
                    "text/html": "<p>html content</p>",
                },
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.output_type == "json"


def test_json_combined_with_console():
    code = "print('hi')\nmy_dict"
    cell = _console_cell(
        code,
        "hi\n",
        outputs=[
            {"type": "data", "data": {"application/json": json.dumps({"a": 1})}},
        ],
    )
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.console_html == "<pre>hi\n</pre>"
    assert out.output_type == "json"


def test_error_output_extraction():
    code = "1 / 0"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "err1",
        "console": [],
        "outputs": [
            {
                "type": "error",
                "ename": "ZeroDivisionError",
                "evalue": "division by zero",
                "traceback": [
                    "Traceback (most recent call last):",
                    '  File "<stdin>", line 1, in <module>',
                    "ZeroDivisionError: division by zero",
                ],
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "error"
    assert "ZeroDivisionError" in out.raw_html
    assert "division by zero" in out.raw_html
    assert "<pre>" in out.raw_html
    assert "<strong>" not in out.raw_html


def test_error_without_traceback():
    code = "raise ValueError"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "err2",
        "console": [],
        "outputs": [
            {
                "type": "error",
                "ename": "ValueError",
                "evalue": "bad value",
                "traceback": [],
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "error"
    assert "ValueError" in out.raw_html
    assert "<pre>" in out.raw_html
    assert "<strong>" not in out.raw_html


def test_error_takes_priority_over_data():
    code = "bad_cell"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "err3",
        "console": [],
        "outputs": [
            {
                "type": "error",
                "ename": "RuntimeError",
                "evalue": "failed",
                "traceback": ["line 1"],
            },
            {"type": "data", "data": {"text/plain": "should not appear"}},
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.output_type == "error"
    assert "RuntimeError" in out.raw_html
    assert "should not appear" not in out.raw_html


def test_error_with_console_output():
    code = "print('before')\n1/0"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "err4",
        "console": [{"name": "stdout", "text": "before\n"}],
        "outputs": [
            {
                "type": "error",
                "ename": "ZeroDivisionError",
                "evalue": "division by zero",
                "traceback": ["traceback line"],
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.console_html == "<pre>before\n</pre>"
    assert out.output_type == "error"


def test_stdout_and_stderr_both_captured():
    code = "print('out')\nprint('err', file=sys.stderr)"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "fff",
        "console": [
            {"name": "stdout", "text": "out\n"},
            {"name": "stderr", "text": "err\n"},
        ],
        "outputs": [],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.console_html == "<pre>out\n</pre>"
    assert "err" in out.stderr_html
    assert 'class="stderr"' in out.stderr_html
    assert out.raw_html == ""


def test_stderr_only_captured():
    code = "import logging; logging.warning('watch out')"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "ggg",
        "console": [{"name": "stderr", "text": "WARNING:root:watch out\n"}],
        "outputs": [],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.console_html == ""
    assert "WARNING:root:watch out" in out.stderr_html


def test_stderr_strips_html():
    code = "err_with_traceback"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "hhh",
        "console": [
            {
                "name": "stderr",
                "text": '<span class="gt">Traceback (most recent call last):</span>\n'
                '  File "<stdin>", line 1\n'
                '<span class="ne">ValueError</span>: oops',
            }
        ],
        "outputs": [],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert "<span" not in out.stderr_html
    assert "Traceback (most recent call last)" in out.stderr_html
    assert "ValueError" in out.stderr_html


def test_mimebundle_svg_fallback():
    code = "svg_fig"
    svg_data = "data:image/svg+xml,...svgcontent..."
    bundle = json.dumps({"image/svg+xml": svg_data})
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "aaa",
        "console": [],
        "outputs": [
            {"type": "data", "data": {"application/vnd.marimo+mimebundle": bundle}}
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert "image/svg+xml" in out.raw_html


def test_mimebundle_html_fallback():
    code = "html_output"
    bundle = json.dumps({"text/html": "<p>Hello</p>"})
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "bbb",
        "console": [],
        "outputs": [
            {"type": "data", "data": {"application/vnd.marimo+mimebundle": bundle}}
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "html"
    assert "<p>Hello</p>" in out.raw_html


def test_mimebundle_text_fallback():
    code = "text_output"
    bundle = json.dumps({"text/plain": "simple text"})
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "ccc",
        "console": [],
        "outputs": [
            {"type": "data", "data": {"application/vnd.marimo+mimebundle": bundle}}
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "text"
    assert "simple text" in out.raw_html


def test_mimebundle_dict_html_fallback():
    code = "html_output_dict"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "bbb",
        "console": [],
        "outputs": [
            {
                "type": "data",
                "data": {
                    "application/vnd.marimo+mimebundle": {"text/html": "<p>Hello</p>"}
                },
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "html"
    assert "<p>Hello</p>" in out.raw_html


def test_mimebundle_dict_text_fallback():
    code = "text_output_dict"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "ccc",
        "console": [],
        "outputs": [
            {
                "type": "data",
                "data": {
                    "application/vnd.marimo+mimebundle": {"text/plain": "simple text"}
                },
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "text"
    assert "simple text" in out.raw_html


def test_mimebundle_dict_svg_fallback():
    code = "svg_fig_dict"
    svg_data = "data:image/svg+xml,...svgcontent..."
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "aaa",
        "console": [],
        "outputs": [
            {
                "type": "data",
                "data": {
                    "application/vnd.marimo+mimebundle": {"image/svg+xml": svg_data}
                },
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert "image/svg+xml" in out.raw_html


def test_standalone_image_png():
    code = "img_png"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "ddd",
        "console": [],
        "outputs": [{"type": "data", "data": {"image/png": _PNG_DATA}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert _PNG_DATA in out.raw_html


def test_standalone_image_jpeg():
    code = "img_jpeg"
    jpeg_data = "data:image/jpeg;base64,/9j/4AAQ..."
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "eee",
        "console": [],
        "outputs": [{"type": "data", "data": {"image/jpeg": jpeg_data}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert "jpeg" in out.raw_html


def test_standalone_image_svg():
    code = "img_svg"
    svg_data = "data:image/svg+xml,...svgcontent..."
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "fff",
        "console": [],
        "outputs": [{"type": "data", "data": {"image/svg+xml": svg_data}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert "svg+xml" in out.raw_html


def test_standalone_image_raw_svg():
    code = "img_raw_svg"
    svg_data = '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><rect x="10" y="10" width="80" height="80" fill="blue"/></svg>'
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "fff",
        "console": [],
        "outputs": [{"type": "data", "data": {"image/svg+xml": svg_data}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    # Should be wrapped as a data URI, not HTML-escaped
    assert "data:image/svg+xml," in out.raw_html
    assert "&lt;svg" not in out.raw_html
    assert 'alt="svg+xml"' in out.raw_html


def test_mimebundle_raw_svg():
    code = "raw_svg_bundle"
    svg_data = (
        '<svg xmlns="http://www.w3.org/2000/svg"><circle cx="50" cy="50" r="40"/></svg>'
    )
    bundle = json.dumps({"image/svg+xml": svg_data})
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "aaa",
        "console": [],
        "outputs": [
            {"type": "data", "data": {"application/vnd.marimo+mimebundle": bundle}}
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert "data:image/svg+xml," in out.raw_html
    assert "&lt;svg" not in out.raw_html


def test_mimebundle_dict_raw_svg():
    code = "raw_svg_dict_bundle"
    svg_data = (
        '<svg xmlns="http://www.w3.org/2000/svg"><rect width="100" height="100"/></svg>'
    )
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "aaa",
        "console": [],
        "outputs": [
            {
                "type": "data",
                "data": {
                    "application/vnd.marimo+mimebundle": {"image/svg+xml": svg_data}
                },
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "figure"
    assert "data:image/svg+xml," in out.raw_html
    assert "&lt;svg" not in out.raw_html


def test_generic_html_output_type():
    code = "html_out"
    html_val = "<div>some generic html</div>"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "ggg",
        "console": [],
        "outputs": [{"type": "data", "data": {"text/html": html_val}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert out.output_type == "html"


def test_multiple_outputs_per_cell():
    code = "multi_output"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "ooo",
        "console": [],
        "outputs": [
            {"type": "data", "data": {"text/plain": "result text"}},
            {"type": "data", "data": {"text/html": "<p>extra</p>"}},
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    assert len(results) == 1
    out = results[_md5(code.strip())]
    assert "result text" in out.raw_html
    assert "<p>extra</p>" in out.raw_html


def test_json_type_prefix_stripping():
    code = "typed_json"
    import json as json_mod

    raw = json_mod.dumps(
        {
            "a": "text/plain+float:1.0",
            "b": "text/plain+int:42",
            "c": "text/plain+bool:True",
            "d": "text/plain+NoneType:None",
            "e": "plain string",
        }
    )
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "json_typed",
        "console": [],
        "outputs": [{"type": "data", "data": {"application/json": raw}}],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.output_type == "json"
    rendered = out.raw_html
    assert "1.0" in rendered
    assert "42" in rendered
    assert "True" in rendered
    assert "None" in rendered
    assert "plain string" in rendered
    assert "text/plain+float" not in rendered


def test_error_null_traceback():
    code = "err_null"

    cell = {
        "code_hash": _md5(code.strip()),
        "id": "err_null",
        "console": [],
        "outputs": [
            {
                "type": "error",
                "ename": "ValueError",
                "evalue": "bad value",
                "traceback": None,
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.output_type == "error"
    assert "ValueError" in out.raw_html
    assert "bad value" in out.raw_html


def test_error_traceback_strips_html():
    code = "err_html"
    cell = {
        "code_hash": _md5(code.strip()),
        "id": "err_html",
        "console": [],
        "outputs": [
            {
                "type": "error",
                "ename": "ValueError",
                "evalue": "bad",
                "traceback": [
                    '<span class="gt">Traceback (most recent call last):</span>',
                    '  File "<stdin>", line 1',
                    '<span class="ne">ValueError</span>: bad',
                ],
            }
        ],
    }
    html = _make_html([cell])
    results = extract_outputs(html)
    out = results[_md5(code.strip())]
    assert out.output_type == "error"
    assert "<span" not in out.raw_html
    assert "Traceback (most recent call last)" in out.raw_html
    assert "ValueError" in out.raw_html
    assert "bad" in out.raw_html


def test_ui_table_repr_rendered_as_text():
    """Under MARIMO_NO_JS, mo.ui.table of a list of dicts degrades to str() of
    the list. Payload captured from marimo 0.26."""
    code = "mo.ui.table(rows)"
    payload = "[{'name': \"OS's share\", 'note': 'a & b, 4 < 5', 'n': 1}]"
    html = _make_html([_data_cell(code, "text/html", payload)])
    out = extract_outputs(html)[_md5(code)]
    assert out.output_type == "text"
    assert out.raw_html == f"<pre>{escape(payload)}</pre>"


def test_plain_table_classified_as_table():
    code = "df"
    payload = '<table border="1" class="dataframe"><thead><tr><th>a</th></tr>'
    payload += "</thead><tbody><tr><td>1</td></tr></tbody></table>"
    html = _make_html([_data_cell(code, "text/html", payload)])
    out = extract_outputs(html)[_md5(code)]
    assert out.output_type == "table"
    assert out.raw_html == payload


# Head and tail of graphviz 14's SVG for `a -> b`, as mo.Html(...pipe("svg"))
# stores it: an XML prolog, a DOCTYPE and comments ahead of the <svg> root.
_GRAPHVIZ_SVG = """<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN"
 "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">
<!-- Generated by graphviz version 14.1.2 (0)
 -->
<!-- Pages: 1 -->
<svg width="62pt" height="116pt"
 viewBox="0.00 0.00 62.00 116.00" xmlns="http://www.w3.org/2000/svg">
<g id="graph0" class="graph" transform="scale(1 1) rotate(0) translate(4 112)">
<!-- a -->
<g id="node1" class="node">
<title>a</title>
<ellipse fill="none" stroke="black" cx="27" cy="-90" rx="27" ry="18"/>
<text xml:space="preserve" text-anchor="middle" x="27" y="-84.95">a</text>
</g>
</g>
</svg>
"""


def test_multiline_html_survives_python_markdown():
    """A multi-line <svg> must reach the page as one raw-HTML block (#32)."""
    markdown = pytest.importorskip("markdown")
    code = "mo.Html(svg)"
    html = _make_html([_data_cell(code, "text/html", _GRAPHVIZ_SVG)])
    out = extract_outputs(html)[_md5(code)]
    assert out.output_type == "html"
    rendered = markdown.markdown(out.raw_html, extensions=["md_in_html"])
    assert "<p>" not in rendered
    assert _GRAPHVIZ_SVG.strip() in rendered


def test_single_line_html_not_wrapped():
    code = "mo.Html(x)"
    payload = '<div class="xr-wrap"><span>x</span></div>'
    html = _make_html([_data_cell(code, "text/html", payload)])
    assert extract_outputs(html)[_md5(code)].raw_html == payload


# go.Figure(go.Bar(x=["a", "b"], y=[1, 2], name="O'Brien <&>"),
# layout={"template": "none"}), as marimo 0.26 stores it under MARIMO_NO_JS.
_PLOTLY_HTML = (
    "<marimo-plotly data-figure='{&quot;data&quot;:&#91;{&quot;name&quot;:&quot;"
    "O&#x27;Brien &#92;u003c&amp;&#92;u003e&quot;,&quot;x&quot;:&#91;&quot;a&quot;"
    ",&quot;b&quot;&#93;,&quot;y&quot;:&#91;1,2&#93;,&quot;type&quot;:&quot;bar"
    "&quot;}&#93;,&quot;layout&quot;:{&quot;template&quot;:{&quot;data&quot;:{"
    "&quot;scatter&quot;:&#91;{&quot;type&quot;:&quot;scatter&quot;}&#93;}},"
    "&quot;dragmode&quot;:&quot;zoom&quot;}}' data-config='{}'></marimo-plotly>"
)


def test_plotly_without_extra_gives_placeholder(monkeypatch):
    monkeypatch.setitem(sys.modules, "kaleido", None)
    code = "fig"
    html = _make_html([_data_cell(code, "text/html", _PLOTLY_HTML)])
    out = extract_outputs(html)[_md5(code)]
    assert out.output_type == "unsupported"
    assert "marimo-md-export[plotly]" in out.raw_html


def test_plotly_render_failure_gives_placeholder(monkeypatch):
    kaleido = pytest.importorskip("kaleido")

    def _fail(*args, **kwargs):
        raise RuntimeError("no browser")

    monkeypatch.setattr(kaleido, "calc_fig_sync", _fail)
    code = "fig"
    html = _make_html([_data_cell(code, "text/html", _PLOTLY_HTML)])
    out = extract_outputs(html)[_md5(code)]
    assert out.raw_html == "<!-- plotly figure not rendered: RuntimeError -->"


def test_plotly_figure_rendered_as_png(monkeypatch):
    """The figure JSON reaches kaleido decoded; the result is a PNG <img>."""
    kaleido = pytest.importorskip("kaleido")
    seen = []

    def _fake(fig, opts):
        seen.append(fig)
        return b"\x89PNG fake"

    monkeypatch.setattr(kaleido, "calc_fig_sync", _fake)
    monkeypatch.setattr(kaleido, "start_sync_server", lambda **kw: None)
    monkeypatch.setattr(kaleido, "stop_sync_server", lambda **kw: None)
    code = "fig"
    html = _make_html([_data_cell(code, "text/html", _PLOTLY_HTML)])
    out = extract_outputs(html)[_md5(code)]
    assert out.output_type == "figure"
    assert out.raw_html == '<img src="data:image/png;base64,iVBORyBmYWtl" alt="png">'
    assert seen[-1]["data"][0]["name"] == "O'Brien <&>"


def test_plotly_renders_with_kaleido():
    pytest.importorskip("kaleido")
    code = "fig"
    html = _make_html([_data_cell(code, "text/html", _PLOTLY_HTML)])
    out = extract_outputs(html)[_md5(code)]
    if "ChromeNotFoundError" in out.raw_html:
        pytest.skip("kaleido needs Chrome")
    assert out.raw_html.startswith('<img src="data:image/png;base64,iVBORw0KGgo')


def _session_cell(code: str, error: tuple[str, str] | None = None) -> dict:
    """A session cell; *error* is (ename, evalue), as marimo 0.23 writes it."""
    outputs = []
    if error is not None:
        ename, evalue = error
        outputs = [{"type": "error", "ename": ename, "evalue": evalue, "code": code}]
    return {"id": "c", "code_hash": _md5(code), "outputs": outputs, "console": []}


def _cell(code: str, raises: str | None = None) -> Cell:
    return Cell(source=code, source_hash=_md5(code), block_text="", raises=raises)


_ANCESTOR = ("Ancestor raised", "An ancestor raised an exception (KeyError): ")


class TestCheckErrors:
    def test_no_errors(self):
        html = _make_html([_session_cell("x = 1")])
        assert check_errors(html, [_cell("x = 1")]) == []

    def test_unmarked_error(self):
        html = _make_html(
            [_session_cell("x = 1"), _session_cell("b", ("KeyError", "'b'"))]
        )
        assert check_errors(html, [_cell("x = 1"), _cell("b")]) == [
            "cell 2 raised KeyError: 'b'"
        ]

    def test_marked_error(self):
        html = _make_html([_session_cell("a", ("ValueError", "v"))])
        assert check_errors(html, [_cell("a", "")]) == []
        assert check_errors(html, [_cell("a", "ValueError")]) == []

    def test_wrong_type(self):
        html = _make_html([_session_cell("a", ("ValueError", "v"))])
        assert check_errors(html, [_cell("a", "KeyError")]) == [
            "cell 1 should raise KeyError but raised ValueError: v"
        ]

    def test_marked_but_did_not_raise(self):
        html = _make_html([_session_cell("a")])
        assert check_errors(html, [_cell("a", "KeyError")]) == [
            "cell 1 is marked `# @raises KeyError` but did not raise"
        ]
        assert check_errors(html, [_cell("a", "")]) == [
            "cell 1 is marked `# @raises` but did not raise"
        ]

    def test_descendant_of_marked_cell_fails(self):
        html = _make_html(
            [_session_cell("a", ("KeyError", "'x'")), _session_cell("b", _ANCESTOR)]
        )
        problems = check_errors(html, [_cell("a", "KeyError"), _cell("b")])
        assert problems == [
            "cell 2 raised Ancestor raised: An ancestor raised an exception (KeyError):"
        ]


def _tabs_fixture(name: str) -> dict:
    """A tabs cell captured from marimo; tests/fixtures/tabs.json says how."""
    path = Path(__file__).parent / "fixtures" / "tabs.json"
    return json.loads(path.read_text())[name]


def test_tabs_extracted_from_escaped_markdown():
    cell = _tabs_fixture("dataframe_markdown_html")
    out = extract_outputs(_make_html([cell]))[cell["code_hash"]]
    assert out.output_type == "tabs"
    assert out.raw_html.startswith("<marimo-tabs")


def test_split_tabs_classifies_each_pane():
    cell = _tabs_fixture("dataframe_markdown_html")
    out = extract_outputs(_make_html([cell]))[cell["code_hash"]]
    tabs = split_tabs(out.raw_html)
    assert [label for label, _ in tabs] == ["Table", "Prose", "Nested"]
    assert [pane and pane[0] for _, pane in tabs] == ["table", "html", "html"]
    assert "<em>html</em>" in str(tabs[2][1])


def test_split_tabs_figure_value_and_nested_tabs():
    cell = _tabs_fixture("figure_value_nested")
    out = extract_outputs(_make_html([cell]))[cell["code_hash"]]
    tabs = split_tabs(out.raw_html)
    assert [label for label, _ in tabs] == ["Fig", "Value", "Inner"]
    fig, value, inner = (pane for _, pane in tabs)
    assert fig == ("figure", _img(_PNG_DATA, "png"))
    assert value == ("html", "<span>42</span>")
    assert inner is not None
    assert inner[0] == "tabs"
    assert [label for label, _ in split_tabs(inner[1])] == ["A", "B [x]"]


def test_split_tabs_without_tabs_element():
    assert split_tabs("<div>no tabs</div>") == []

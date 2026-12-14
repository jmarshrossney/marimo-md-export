"""Extract cell outputs from marimo's HTML export."""

# Marimo HTML export structure (verified against marimo 0.23.3):
#
# The exported HTML is a SPA. Cell outputs are embedded as JSON inside a
# <script> tag that defines `window.__MARIMO_MOUNT_CONFIG__`.  The relevant
# path is:
#
#   __MARIMO_MOUNT_CONFIG__.session.cells[]
#     .code_hash  — MD5 hex digest of cell source (stripped)
#     .id         — marimo's internal cell identifier (e.g. "aaa", "bbb")
#     .outputs[]
#       .type     — "data" or "error"
#       .data     — dict of MIME type → value (for type "data")
#       .ename    — exception class name (for type "error")
#       .evalue   — exception message (for type "error")
#       .traceback — list of traceback lines (for type "error")
#     .console[]
#       .name     — "stdout" or "stderr"
#       .text     — console text content
#
# Supported MIME types:
#   application/vnd.marimo+mimebundle
#       JSON string; may contain image/png, image/svg+xml, text/html, text/plain
#   image/*           — standalone images (png, jpeg, svg+xml, etc.)
#   application/json  — pretty-printed JSON (dicts, lists, etc.)
#   text/latex        — LaTeX math (wrapped in $$ delimiters)
#   text/csv          — CSV data (rendered as code block)
#   text/html         — raw markup; under MARIMO_NO_JS a table is a plain <table>
#                       or, for non-DataFrame data, a repr; a plotly figure is
#                       <marimo-plotly data-figure=...>
#   text/markdown     — rendered markdown (text/html output from mo.md); under
#                       MARIMO_NO_JS also mo.ui.tabs, as escaped <marimo-tabs>
#   text/plain        — plain text
#   Unsupported types (vega, jupyter widgets, etc.) produce a placeholder comment.

import ast
import base64
import json
import pprint
import re
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from html import escape, unescape
from typing import Any
from urllib.parse import quote as _url_quote

from bs4 import BeautifulSoup, Tag

from .models import Cell, ExtractedOutput

_SESSION_CELLS_RE = re.compile(
    r'"session"\s*:\s*\{"cells"\s*:\s*\[',
)

_decoder = json.JSONDecoder()


def _extract_session_cells_raw(html: bytes) -> str:
    """Return the raw JSON string for session.cells from the HTML.

    Uses json.JSONDecoder.raw_decode to correctly handle brackets inside
    JSON string values.
    """
    text = html.decode("utf-8", errors="replace")
    m = _SESSION_CELLS_RE.search(text)
    if m is None:
        return "[]"

    start = m.end() - 1  # position of the opening '['
    try:
        _, end = _decoder.raw_decode(text, idx=start)
    except json.JSONDecodeError:
        return "[]"

    return text[start:end]


def _img(src: str, alt: str) -> str:
    return f'<img src="{escape(src, quote=True)}" alt="{escape(alt, quote=True)}">'


def _html_to_plain_text(html_str: str) -> str:
    """Strip HTML markup from a string, leaving only plain text.

    Used to clean Pygments-highlighted traceback output that marimo includes
    in error-cell stderr entries.
    """
    text = unescape(html_str)
    text = re.sub(r"<[^>]+>", "", text)
    return unescape(text)


def _html_block(html: str) -> str:
    """Wrap multi-line passthrough HTML in a <div> so markdown keeps it whole.

    Python-Markdown treats a multi-line fragment whose root is not a block
    element (an <svg>, say) as paragraph text, splitting it at comments and
    wrapping the pieces in <p>, which breaks an SVG out of its namespace. A
    <div> root makes the whole fragment one raw-HTML block.
    """
    return f"<div>\n{html}\n</div>" if "\n" in html else html


def _render_plotly(html: str) -> tuple[str, str]:
    """Rasterise a ``<marimo-plotly>`` figure to a PNG ``<img>``.

    ``data-figure`` is the figure's full JSON, so kaleido can render it from
    the export alone. Needs the ``plotly`` extra; without it, or if rendering
    fails (e.g. no Chromium-based browser), returns a placeholder comment
    instead.
    """
    try:
        import kaleido
    except ImportError:
        return (
            "unsupported",
            "<!-- unsupported output type: plotly "
            "(install marimo-md-export[plotly] to render it) -->",
        )
    elem = BeautifulSoup(html, "lxml").find("marimo-plotly")
    try:
        fig = json.loads(str(elem and elem.get("data-figure")))
        png = kaleido.calc_fig_sync(fig, opts={"format": "png"})
    except Exception as e:
        return "unsupported", f"<!-- plotly figure not rendered: {type(e).__name__} -->"
    src = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    return "figure", f'<img src="{src}" alt="png">'


@contextmanager
def _kaleido_server(needed: bool) -> Iterator[None]:
    """Hold one headless browser open across every plotly figure in an export.

    kaleido otherwise starts and stops the browser for each figure, ~2s apiece.
    ``start_sync_server`` hangs if there is no browser, so a one-off render
    goes first: it raises cleanly instead, and figures then fall back to
    placeholders one at a time.
    """
    started = False
    if needed:
        try:
            import kaleido

            kaleido.calc_fig_sync({"data": []}, opts={"format": "png"})
            kaleido.start_sync_server(silence_warnings=True)
            started = True
        except Exception:
            pass
    try:
        yield
    finally:
        if started:
            kaleido.stop_sync_server(silence_warnings=True)  # pyright: ignore[reportPossiblyUnboundVariable]


def _format_error(output: dict) -> str:
    """Format an error output as plain text in a <pre> block.

    Error outputs have: ename, evalue, traceback fields.
    The traceback may be None when marimo truncates it.
    """
    ename = output.get("ename", "Error") or "Error"
    evalue = output.get("evalue", "") or ""
    traceback_lines = output.get("traceback") or []
    traceback_text = "\n".join(traceback_lines)
    if traceback_text.strip():
        traceback_text = _html_to_plain_text(traceback_text)
        combined = f"{traceback_text}\n{ename}: {evalue}"
    else:
        combined = f"{ename}: {evalue}"
    return f"<pre>{escape(combined)}</pre>"


_TAG_RE = re.compile(r"<[A-Za-z/!]")

_MARIMO_TYPE_RE = re.compile(r"^text/plain(?:\+(\w+))?:(.*)$", re.DOTALL)


def _strip_marimo_type_prefixes(obj: object) -> object:
    """Recursively strip marimo type prefixes from JSON values.

    Marimo encodes typed values as ``"text/plain+float:1.0"`` in
    ``application/json`` output.  This helper converts them back to their
    native Python types so the rendered JSON is clean.
    """
    if isinstance(obj, str):
        m = _MARIMO_TYPE_RE.match(obj)
        if m:
            type_tag, raw = m.group(1), m.group(2)
            if type_tag == "float":
                try:
                    return float(raw)
                except ValueError:
                    return raw
            if type_tag == "int":
                try:
                    return int(raw)
                except ValueError:
                    return raw
            if type_tag == "bool":
                return raw.lower() == "true"
            if type_tag in ("none", "NoneType"):
                return None
            return raw
        return obj
    if isinstance(obj, list):
        return [_strip_marimo_type_prefixes(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _strip_marimo_type_prefixes(v) for k, v in obj.items()}
    return obj


def _classify_and_build(
    data: dict[str, str],
) -> tuple[str, str] | None:
    """Pick one MIME type out of a cell's output and render it.

    ``data`` maps MIME type → value, as marimo stored it in the session JSON.
    A cell can carry several representations of the same result; this walks
    them in a fixed priority order and returns the first that is renderable,
    as ``(output_type, html)``, or ``None`` if none is. The ``output_type`` is
    a label for downstream formatting, not a MIME type. The ``html`` is a
    fragment to write into the markdown, except for ``markdown`` and ``latex``
    where it is the source itself.

    Priority order, first match wins:

    1. ``application/vnd.marimo+mimebundle`` -- marimo's own bundle, holding
       several representations of one object. Its inner keys are searched in
       the order png, svg, html, plain and handled as the standalone types
       below.
    2. ``image/*`` (png, jpeg, gif, svg+xml, tiff, avif, bmp, webp) → an
       ``<img>`` tag. The value is already a data URI, except for a raw SVG,
       which gets wrapped in one. Type ``figure``.
    3. ``application/json`` → pretty-printed with ``pprint`` inside ``<pre>``.
       marimo tags scalars in JSON output as e.g. ``marimo/float:1.5``, so the
       tags are stripped first. Falls back to the raw text if it will not
       parse. Type ``json``.
    4. ``text/latex`` → normalised to a ``$$...$$`` display block, or left as
       inline ``$...$`` if that is how it arrived. Emitted as LaTeX source,
       not HTML. Type ``latex``.
    5. ``text/csv`` → escaped inside ``<pre><code>``. Type ``csv``.
    6. ``text/markdown``, but only when no ``text/html`` accompanies it →
       passed through as markdown source, unless it is an escaped
       ``<marimo-tabs>``, which is how ``mo.ui.tabs`` arrives (type
       ``tabs``, whose panes ``split_tabs`` classifies). Under ``MARIMO_NO_JS=true`` a
       ``mo.md()`` cell emits its source here, so taking it ahead of
       ``text/html`` keeps it from being wrapped in ``<pre>``. Type
       ``markdown``.
    7. ``text/html`` → one of seven shapes, decided by inspecting the payload:
       a ``<pre>`` wrapper, which marimo uses for a plain value and whose
       content is a Python repr, so the quotes are stripped and the content
       re-escaped (type ``text``); a ``<marimo-plotly>`` figure, rasterised
       by ``_render_plotly`` (type ``figure``); a ``<marimo-tabs>`` (type
       ``tabs``); a ``<marimo-mime-renderer>``, which is how a tab holds a
       figure, classified by its own MIME type and data; a bare list or dict repr with
       no markup, which is what ``mo.ui.table`` of non-DataFrame data degrades
       to under ``MARIMO_NO_JS``, escaped inside ``<pre>`` (type ``text``); a
       ``<table>``, labelled ``table`` so ``inject`` can turn it into GFM; or
       anything else, passed through verbatim, inside a ``<div>`` if it spans
       several lines (type ``html``).
    8. ``text/plain`` → escaped inside ``<pre>``, with repr quotes stripped as
       above. Type ``text``.
    9. A known-unrenderable type (vega, vega-lite, jupyter widgets,
       ``text/password``) → an HTML comment naming it, so the gap in the
       document is visible rather than silent. Type ``unsupported``.

    On escaping: marimo stores ``text/html`` and ``text/markdown`` raw, so
    entities in them belong to the payload and must survive to the output.
    The exception is the repr inside a ``<pre>``, which marimo really does
    escape. See the comment on ``decoded`` below.
    """
    bundle_raw = data.get("application/vnd.marimo+mimebundle")
    if bundle_raw:
        if isinstance(bundle_raw, dict):
            bundle = bundle_raw
        else:
            try:
                bundle = json.loads(bundle_raw)
            except json.JSONDecodeError:
                bundle = {}
        for mime_key in ("image/png", "image/svg+xml", "text/html", "text/plain"):
            val = bundle.get(mime_key)
            if val:
                if mime_key.startswith("image/"):
                    if mime_key == "image/svg+xml" and not val.startswith("data:"):
                        val = f"data:image/svg+xml,{_url_quote(val, safe='')}"
                    return (
                        "figure",
                        _img(val, mime_key.split("/")[1]),
                    )
                if mime_key == "text/html":
                    return "html", _html_block(val)
                if mime_key == "text/plain" and val.strip():
                    return (
                        "text",
                        f"<pre>{escape(val)}</pre>",
                    )

    for mime_type in (
        "image/png",
        "image/jpeg",
        "image/gif",
        "image/svg+xml",
        "image/tiff",
        "image/avif",
        "image/bmp",
        "image/webp",
    ):
        img_val = data.get(mime_type)
        if img_val:
            if mime_type == "image/svg+xml" and not img_val.startswith("data:"):
                img_val = f"data:image/svg+xml,{_url_quote(img_val, safe='')}"
            fmt = mime_type.split("/")[1]
            return (
                "figure",
                _img(img_val, fmt),
            )

    json_val = data.get("application/json")
    if json_val:
        try:
            parsed = json.loads(json_val)
            cleaned = _strip_marimo_type_prefixes(parsed)
            formatted = pprint.pformat(cleaned)
        except (json.JSONDecodeError, TypeError):
            formatted = json_val
        return (
            "json",
            f"<pre>{escape(formatted)}</pre>",
        )

    latex_val = data.get("text/latex", "")
    if latex_val and latex_val.strip():
        content = latex_val.strip()
        if content.startswith("$$") and content.endswith("$$"):
            return "latex", content
        if (
            content.startswith("$")
            and content.endswith("$")
            and not content.startswith("$$")
        ):
            return "latex", f"${content[1:-1]}$"
        return "latex", f"$$\n{content}\n$$"

    csv_val = data.get("text/csv", "")
    if csv_val and csv_val.strip():
        return (
            "csv",
            f"<pre><code>{escape(csv_val)}</code></pre>",
        )

    # Because the HTML export runs with MARIMO_NO_JS=true, mo.md() emits its
    # own markdown source here rather than rendered HTML -- including the
    # interpolated values of an f-string. Take it ahead of text/html so it is
    # never wrapped in <pre> or bracket-escaped. Only cells that are genuinely
    # a mo.md() call get passed through verbatim; see inject._format_output.
    md_val = data.get("text/markdown")
    if md_val and not data.get("text/html"):
        if md_val.startswith("&lt;marimo-tabs"):
            return "tabs", unescape(md_val)
        return "markdown", md_val

    html_val = data.get("text/html")
    if html_val:
        # marimo stores text/html raw, so any entities in it are the element's
        # own escaping rather than a layer to strip: decoding &#x27; inside a
        # single-quoted attribute closes it early and the rest of the value
        # leaks out of the tag. `decoded` is therefore a view used to classify
        # the payload and to read the content of a <pre>, whose repr marimo
        # really does escape; anything passed through verbatim keeps html_val.
        decoded = unescape(html_val)
        pre_match = re.match(r"<pre[^>]*>(.*?)</pre>", decoded, re.DOTALL)
        if pre_match:
            content = pre_match.group(1)
            if (
                content.startswith(("'", '"'))
                and content.endswith(("'", '"'))
                and len(content) >= 2
            ):
                with suppress(ValueError, SyntaxError):
                    content = ast.literal_eval(content)
                if isinstance(content, str):
                    return (
                        "text",
                        f"<pre>{escape(content)}</pre>",
                    )
            return (
                "text",
                f"<pre>{escape(content)}</pre>",
            )
        if decoded.startswith("<marimo-plotly"):
            return _render_plotly(html_val)
        if decoded.startswith("<marimo-tabs"):
            return "tabs", html_val
        if decoded.startswith("<marimo-mime-renderer"):
            elem = BeautifulSoup(html_val, "lxml").find("marimo-mime-renderer")
            with suppress(json.JSONDecodeError, TypeError, AttributeError):
                mime = json.loads(str(elem and elem.get("data-mime")))
                return _classify_and_build(
                    {mime: json.loads(str(elem and elem.get("data-data")))}
                )
        if decoded.startswith(("[", "{")) and not _TAG_RE.search(decoded):
            return "text", f"<pre>{escape(decoded)}</pre>"
        if "<table" in decoded:
            return "table", html_val
        return "html", _html_block(html_val)

    plain = data.get("text/plain", "")
    if plain and plain.strip():
        if (
            plain.startswith(("'", '"'))
            and plain.endswith(("'", '"'))
            and len(plain) >= 2
        ):
            with suppress(ValueError, SyntaxError):
                plain = ast.literal_eval(plain)
        return (
            "text",
            f"<pre>{escape(plain)}</pre>",
        )

    unsupported = {
        "application/vnd.vega.v5+json",
        "application/vnd.vega.v6+json",
        "application/vnd.vegalite.v5+json",
        "application/vnd.vegalite.v6+json",
        "application/vnd.jupyter.widget-view+json",
        "text/password",
    }
    for mime_type in unsupported:
        if mime_type in data:
            return (
                "unsupported",
                f"<!-- unsupported output type: {escape(mime_type)} -->",
            )

    return None


def split_tabs(html: str) -> list[tuple[str, tuple[str, str] | None]]:
    """Split a ``<marimo-tabs>`` element into its labels and panes.

    The labels are ``data-tabs``, a JSON list of HTML strings, and each pane is
    a child ``<div data-kind="tab">``, classified as a ``text/html`` output by
    ``_classify_and_build``. A nested ``mo.ui.tabs`` arrives wrapped in a
    ``<marimo-ui-element>``, which is unwrapped so it classifies as ``tabs``.
    """
    tabs = BeautifulSoup(html, "lxml").find("marimo-tabs")
    if tabs is None:
        return []
    try:
        labels = json.loads(str(tabs.get("data-tabs") or "[]"))
    except json.JSONDecodeError:
        return []
    panes = tabs.find_all("div", attrs={"data-kind": "tab"}, recursive=False)
    result = []
    for label, pane in zip(labels, panes, strict=False):
        children = [
            c for c in pane.contents if isinstance(c, Tag) or c.get_text().strip()
        ]
        if (
            len(children) == 1
            and isinstance(children[0], Tag)
            and children[0].name == "marimo-ui-element"
        ):
            pane = children[0]
        text = BeautifulSoup(label, "lxml").get_text(" ", strip=True)
        result.append(
            (text, _classify_and_build({"text/html": pane.decode_contents()}))
        )
    return result


def extract_outputs(
    html: bytes,
) -> dict[str, ExtractedOutput]:
    """Extract rendered outputs from the marimo HTML export.

    Returns a dict mapping source_hash → ExtractedOutput for each cell
    that has a renderable output. The cell_id is populated from marimo's
    internal cell identifier.

    If a cell has multiple renderable outputs, all are collected and joined
    (in MIME-type priority order). Console output (stdout and stderr) is
    always captured independently.
    """
    cells_raw = _extract_session_cells_raw(html)
    try:
        cells = json.loads(cells_raw)
    except json.JSONDecodeError:
        return {}

    with _kaleido_server("<marimo-plotly" in cells_raw):
        return _collect_outputs(cells)


def _collect_outputs(cells: list[Any]) -> dict[str, ExtractedOutput]:
    results: dict[str, ExtractedOutput] = {}

    for cell in cells:
        code_hash = cell.get("code_hash")
        cell_id = cell.get("id", "")

        stdout = "".join(
            c.get("text", "")
            for c in cell.get("console", [])
            if c.get("name") == "stdout"
        )
        console_html = f"<pre>{escape(stdout)}</pre>" if stdout.strip() else ""

        stderr = "".join(
            c.get("text", "")
            for c in cell.get("console", [])
            if c.get("name") == "stderr"
        )
        stderr = _html_to_plain_text(stderr) if stderr.strip() else ""
        stderr_html = (
            f'<pre class="stderr">{escape(stderr)}</pre>' if stderr.strip() else ""
        )

        media_parts = []
        for c in cell.get("console", []):
            if c.get("type") != "streamMedia":
                continue
            mimetype = c.get("mimetype", "")
            data = c.get("data", "")
            if mimetype.startswith("image/") and data:
                fmt = mimetype.split("/")[1]
                media_parts.append(_img(data, fmt))
        media_html = "\n".join(media_parts)

        output_parts: list[tuple[str, str]] = []
        for output in cell.get("outputs", []):
            if output.get("type") == "error":
                error_html = _format_error(output)
                if error_html:
                    output_parts.append(("error", error_html))
                    break
            data = output.get("data", {})
            classified = _classify_and_build(data)
            if classified is None:
                continue
            output_parts.append(classified)

        raw_html = "\n\n".join(html for _, html in output_parts) if output_parts else ""
        output_type = output_parts[0][0] if output_parts else "unknown"

        if not console_html and not stderr_html and not media_html and not raw_html:
            continue

        results[code_hash] = ExtractedOutput(
            raw_html=raw_html,
            output_type=output_type,
            cell_id=cell_id,
            console_html=console_html,
            stderr_html=stderr_html,
            media_html=media_html,
        )

    return results


def check_errors(html: bytes, cells: list[Cell]) -> list[str]:
    """Return a message for each cell whose errors do not match its marker.

    A cell marked ``# @raises`` must raise, and ``# @raises Type`` must raise
    ``Type``; any other cell must not raise. A cell whose ancestor raised
    reports an error of its own, so it fails unless it is marked too. Cells
    are numbered from 1 in notebook order.
    """
    markers = {c.source_hash: c.raises for c in cells}
    try:
        session = json.loads(_extract_session_cells_raw(html))
    except json.JSONDecodeError:
        return []
    problems = []
    for i, cell in enumerate(session, start=1):
        expected = markers.get(cell.get("code_hash"))
        error = next(
            (o for o in cell.get("outputs", []) if o.get("type") == "error"), None
        )
        if error is None:
            if expected is not None:
                marker = f"@raises {expected}".rstrip()
                problems.append(f"cell {i} is marked `# {marker}` but did not raise")
            continue
        raised = f"{error.get('ename', 'Error')}: {error.get('evalue', '')}".rstrip()
        if expected is None:
            problems.append(f"cell {i} raised {raised}")
        elif expected and error.get("ename") != expected:
            problems.append(f"cell {i} should raise {expected} but raised {raised}")
    return problems

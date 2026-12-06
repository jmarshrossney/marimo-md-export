"""Data types shared between the parsing and injection stages."""

from dataclasses import dataclass, field


@dataclass
class Cell:
    """A fenced code block in the markdown export."""

    source: str
    source_hash: str
    block_text: str
    suppressed: bool = False
    hide_code: bool = False
    overflow: str | None = None
    is_mo_md: bool = False
    # From `# @raises [Type]`: None if unmarked, "" if any exception will do.
    raises: str | None = None


@dataclass
class ExtractedOutput:
    """The rendered output scraped from the HTML export for one cell."""

    raw_html: str
    output_type: str
    cell_id: str = ""
    console_html: str = field(default="")
    stderr_html: str = field(default="")
    media_html: str = field(default="")

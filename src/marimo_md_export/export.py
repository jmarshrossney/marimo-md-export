"""Run marimo's markdown and HTML exports, and read the notebook's script block."""

import os
import re
import subprocess
import sys
import tempfile
import threading
import tomllib
from pathlib import Path

import yaml

# Reference implementation from the PEP 723 specification.
_SCRIPT_BLOCK_RE = re.compile(
    r"(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$"
)


class CellErrorsError(RuntimeError):
    """Raised when the export succeeded but one or more cells raised."""


def _run_with_visible_output(
    cmd: list[str], *, env: dict[str, str], timeout: int | None
) -> subprocess.CompletedProcess[str]:
    """Run *cmd* with stdout inherited (visible) and stderr captured."""
    stderr_lines: list[str] = []

    def _reader(pipe: subprocess.Popen) -> None:
        assert pipe.stderr is not None
        for line in pipe.stderr:
            sys.stderr.write(line)
            stderr_lines.append(line)

    with subprocess.Popen(
        cmd, stdout=None, stderr=subprocess.PIPE, text=True, env=env
    ) as process:
        t = threading.Thread(target=_reader, args=(process,), daemon=True)
        t.start()
        try:
            returncode = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise
        t.join(timeout=5)
        return subprocess.CompletedProcess(
            cmd, returncode, stdout="", stderr="".join(stderr_lines)
        )


def export_html(
    notebook: Path,
    extra_args: list[str] | None = None,
    sandbox: bool = False,
    timeout: int | None = 120,
    allow_errors: bool = False,
) -> bytes:
    """Run ``marimo export html`` on *notebook* and return the HTML.

    marimo exits 1 but still writes the file when a cell raises. That raises
    ``CellErrorsError`` unless *allow_errors* is set; any other failure raises
    ``RuntimeError``.
    """
    with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
        tmp = Path(f.name)
    try:
        cmd = [
            "marimo",
            "export",
            "html",
            str(notebook),
            "-o",
            str(tmp),
            "--include-code",
            "--force",
        ]
        if sandbox:
            cmd.append("--sandbox")
        else:
            cmd.append("--no-sandbox")
        if extra_args:
            cmd.append("--")
            cmd.extend(extra_args)
        env = os.environ.copy()
        env["MPLBACKEND"] = "Agg"
        # Render outputs as though no JavaScript were available. This makes
        # mo.md() emit its own (post-interpolation) markdown source instead of
        # rendered HTML, which is what lets f-string cells survive as plain
        # markdown -- see parse_html._classify_and_build. It also downgrades
        # interactive widgets to static representations, which is what we want
        # for a static markdown export.
        env["MARIMO_NO_JS"] = "true"
        try:
            result = _run_with_visible_output(cmd, env=env, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RuntimeError(
                f"marimo export html timed out after {timeout}s.\n"
                "Try passing --sandbox to run in an isolated environment."
            ) from None
        if result.returncode not in (0, 1):
            raise RuntimeError(f"marimo export html failed:\n{result.stderr}")
        html = tmp.read_bytes()
        if result.returncode == 1 and not html:
            raise RuntimeError(f"marimo export html failed:\n{result.stderr}")
        if result.returncode == 1 and not allow_errors:
            raise CellErrorsError("one or more cells raised an exception")
        return html
    finally:
        tmp.unlink(missing_ok=True)


def export_md(
    notebook: Path,
    sandbox: bool = False,
    timeout: int | None = 120,
) -> str:
    """Run ``marimo export md`` on *notebook* and return the markdown.

    marimo does not run the notebook for this export. Raises ``RuntimeError`` if
    the export fails or times out.
    """
    with tempfile.NamedTemporaryFile(suffix=".md", delete=False) as f:
        tmp = Path(f.name)
    try:
        cmd = ["marimo", "export", "md", str(notebook), "-o", str(tmp), "--force"]
        if sandbox:
            cmd.append("--sandbox")
        else:
            cmd.append("--no-sandbox")
        env = os.environ.copy()
        env["MPLBACKEND"] = "Agg"
        try:
            result = _run_with_visible_output(cmd, env=env, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RuntimeError(
                f"marimo export md timed out after {timeout}s.\n"
                "Try passing --sandbox to run in an isolated environment."
            ) from None
        if result.returncode not in (0, 1):
            raise RuntimeError(f"marimo export md failed:\n{result.stderr}")
        md = tmp.read_text(encoding="utf-8")
        if result.returncode == 1 and not md:
            raise RuntimeError(f"marimo export md failed:\n{result.stderr}")
        return md
    finally:
        tmp.unlink(missing_ok=True)


def read_script_config(source: str) -> dict:
    """Return the ``[tool.marimo-md-export]`` table from a notebook's script block.

    The block is the PEP 723 ``script`` block; with none, return an empty dict.

    Raises ``ValueError`` if the block is not valid TOML, or if the table, its
    ``frontmatter`` sub-table, its ``output`` key or its ``allow-errors`` key
    has the wrong type.
    """
    match = next(
        (m for m in _SCRIPT_BLOCK_RE.finditer(source) if m["type"] == "script"), None
    )
    if match is None:
        return {}
    content = "".join(
        line[2:] if line.startswith("# ") else line[1:]
        for line in match.group("content").splitlines(keepends=True)
    )
    try:
        metadata = tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Invalid TOML in the notebook's script block: {exc}") from exc
    config = metadata.get("tool", {}).get("marimo-md-export", {})
    if not isinstance(config, dict):
        raise ValueError("[tool.marimo-md-export] must be a table")
    if not isinstance(config.get("frontmatter", {}), dict):
        raise ValueError("[tool.marimo-md-export.frontmatter] must be a table")
    if not isinstance(config.get("output", ""), str):
        raise ValueError("[tool.marimo-md-export] output must be a string")
    if not isinstance(config.get("allow-errors", False), bool):
        raise ValueError("[tool.marimo-md-export] allow-errors must be a boolean")
    return config


def rewrite_frontmatter(md: str, extra: dict | None = None) -> str:
    """Drop the ``header:`` key from the YAML frontmatter and merge in *extra*.

    ``marimo export md`` copies the notebook's script header into ``header:``,
    which is removed. Keys in *extra*, normally the
    ``[tool.marimo-md-export.frontmatter]`` table, are merged in and override
    any key marimo wrote. An empty frontmatter is dropped entirely.

    Markdown with an unclosed or unparseable frontmatter, or none, is returned
    unchanged.
    """
    if not md.startswith("---\n"):
        return md

    close = md.find("\n---", 3)
    if close == -1:
        return md

    try:
        frontmatter = yaml.safe_load(md[4 : close + 1])
    except yaml.YAMLError:
        return md
    if not isinstance(frontmatter, dict):
        return md
    if "header" not in frontmatter and not extra:
        return md

    frontmatter.pop("header", None)
    frontmatter.update(extra or {})

    rest = md[close + 4 :].removeprefix("\n")
    if not frontmatter:
        return rest.lstrip("\n")
    dumped = yaml.dump(frontmatter, sort_keys=False, allow_unicode=True)
    return f"---\n{dumped}---\n{rest}"

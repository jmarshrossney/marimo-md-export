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


_MARIMO_NOT_FOUND = (
    "marimo was not found on PATH. Without --sandbox, the notebook runs with "
    "the first marimo on PATH: activate your project's environment, or use "
    "`uv run`, or pass --sandbox."
)


def _marimo(sandbox: bool) -> list[str]:
    """Return the command that runs marimo.

    Without ``sandbox``, the first ``marimo`` on ``PATH``, so the notebook runs
    in the caller's environment (a project's, under ``uv run``) rather than
    this tool's. With it, this tool's own marimo, since the notebook runs in an
    environment built from its script block either way.
    """
    return [sys.executable, "-m", "marimo"] if sandbox else ["marimo"]


def _run_with_visible_output(
    cmd: list[str], *, env: dict[str, str], timeout: int | None
) -> subprocess.CompletedProcess[str]:
    """Run *cmd* with stdout inherited (visible) and stderr captured.

    Raises ``RuntimeError`` if marimo is not on ``PATH``.
    """
    stderr_lines: list[str] = []

    def _reader(pipe: subprocess.Popen) -> None:
        assert pipe.stderr is not None
        for line in pipe.stderr:
            sys.stderr.write(line)
            stderr_lines.append(line)

    try:
        process = subprocess.Popen(
            cmd, stdout=None, stderr=subprocess.PIPE, text=True, env=env
        )
    except FileNotFoundError:
        raise RuntimeError(_MARIMO_NOT_FOUND) from None
    with process:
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
) -> bytes:
    """Run ``marimo export html`` on *notebook* and return the HTML.

    marimo exits 1 but still writes the file when a cell raises, so that HTML
    is returned; ``parse_html.check_errors`` decides whether the errors were
    expected. Any other failure raises ``RuntimeError``.

    marimo also saves the run as the notebook's session snapshot, which molab
    and GitHub previews read, and the ``MARIMO_NO_JS`` run leaves raw markdown
    in it. An existing snapshot is put back afterwards; see issue #54.
    """
    snapshot = notebook.parent / "__marimo__" / "session" / f"{notebook.name}.json"
    saved = snapshot.read_bytes() if snapshot.exists() else None
    with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
        tmp = Path(f.name)
    try:
        cmd = [
            *_marimo(sandbox),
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
        return html
    finally:
        tmp.unlink(missing_ok=True)
        if saved is not None:
            snapshot.write_bytes(saved)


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
        cmd = [
            *_marimo(sandbox),
            "export",
            "md",
            str(notebook),
            "-o",
            str(tmp),
            "--force",
        ]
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


_CONFIG_TYPES: dict[str, type] = {
    "output": str,
    "frontmatter": dict,
    "assets-dir": str,
    "overflow": str,
    "timeout": int,
    "marimo-args": list,
}
_TYPE_NAMES = {str: "a string", dict: "a table", int: "an integer", list: "a list"}


def read_script_config(source: str) -> dict:
    """Return the ``[tool.marimo-md-export]`` table from a notebook's script block.

    The block is the PEP 723 ``script`` block; with none, return an empty dict.

    Raises ``ValueError`` if the block is not valid TOML, if the table is not a
    table, if it has a key other than those in ``_CONFIG_TYPES``, or if a value
    has the wrong type: ``overflow`` must be ``"wrap"`` or ``"scroll"``,
    ``timeout`` a positive integer and ``marimo-args`` a list of strings.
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
    if "allow-errors" in config:
        raise ValueError(
            "[tool.marimo-md-export] allow-errors was removed: "
            "mark each cell that raises on purpose with `# @raises` instead"
        )
    for key, value in config.items():
        expected = _CONFIG_TYPES.get(key)
        if expected is None:
            raise ValueError(
                f"[tool.marimo-md-export] has unknown key {key!r}; "
                f"expected one of {', '.join(_CONFIG_TYPES)}"
            )
        if key == "frontmatter" and not isinstance(value, dict):
            raise ValueError("[tool.marimo-md-export.frontmatter] must be a table")
        if not isinstance(value, expected) or isinstance(value, bool):
            raise ValueError(
                f"[tool.marimo-md-export] {key} must be {_TYPE_NAMES[expected]}"
            )
    if config.get("overflow", "wrap") not in ("wrap", "scroll"):
        raise ValueError("[tool.marimo-md-export] overflow must be 'wrap' or 'scroll'")
    if config.get("timeout", 1) <= 0:
        raise ValueError("[tool.marimo-md-export] timeout must be positive")
    if not all(isinstance(arg, str) for arg in config.get("marimo-args", [])):
        raise ValueError(
            "[tool.marimo-md-export] marimo-args must be a list of strings"
        )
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

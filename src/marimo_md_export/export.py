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
) -> bytes:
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
            )
        if result.returncode not in (0, 1):
            raise RuntimeError(f"marimo export html failed:\n{result.stderr}")
        html = tmp.read_bytes()
        if result.returncode == 1 and not html:
            raise RuntimeError(f"marimo export html failed:\n{result.stderr}")
        return html
    finally:
        tmp.unlink(missing_ok=True)


def export_md(
    notebook: Path,
    sandbox: bool = False,
    timeout: int | None = 120,
) -> str:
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
            )
        if result.returncode not in (0, 1):
            raise RuntimeError(f"marimo export md failed:\n{result.stderr}")
        md = tmp.read_text(encoding="utf-8")
        if result.returncode == 1 and not md:
            raise RuntimeError(f"marimo export md failed:\n{result.stderr}")
        return md
    finally:
        tmp.unlink(missing_ok=True)


def _script_frontmatter(header: str) -> dict:
    """Return the ``[tool.marimo-md-export.frontmatter]`` table from a PEP 723
    script block, or an empty dict if there is none."""
    match = next(
        (m for m in _SCRIPT_BLOCK_RE.finditer(header) if m["type"] == "script"), None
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
        raise ValueError(f"Invalid TOML in the notebook's script block: {exc}")
    table = metadata.get("tool", {}).get("marimo-md-export", {}).get("frontmatter")
    if table is None:
        return {}
    if not isinstance(table, dict):
        raise ValueError("[tool.marimo-md-export.frontmatter] must be a table")
    return table


def rewrite_frontmatter(md: str) -> str:
    """Drop the ``header:`` key from the YAML frontmatter and merge in extra keys.

    ``marimo export md`` copies the notebook's script header into ``header:``.
    Keys under ``[tool.marimo-md-export.frontmatter]`` in its PEP 723 block are
    merged into the frontmatter, overriding any key marimo wrote. The header
    itself is removed, and an empty frontmatter is dropped entirely.

    Markdown without a closed, parseable frontmatter mapping, or whose
    frontmatter has no ``header:`` key, is returned unchanged.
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
    if not isinstance(frontmatter, dict) or "header" not in frontmatter:
        return md

    header = frontmatter.pop("header")
    if isinstance(header, str):
        frontmatter.update(_script_frontmatter(header))

    rest = md[close + 4 :].removeprefix("\n")
    if not frontmatter:
        return rest.lstrip("\n")
    dumped = yaml.dump(frontmatter, sort_keys=False, allow_unicode=True)
    return f"---\n{dumped}---\n{rest}"

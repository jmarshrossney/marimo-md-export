import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from marimo_md_export.export import (
    export_html,
    export_md,
    rewrite_frontmatter,
    _run_with_visible_output,
)


def _failed_result(
    stderr: str = "error", returncode: int = 2
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=["marimo"], returncode=returncode, stdout="", stderr=stderr
    )


def test_export_html_error_raises():
    with patch(
        "marimo_md_export.export._run_with_visible_output",
        return_value=_failed_result("something went wrong"),
    ):
        with pytest.raises(RuntimeError, match="marimo export html failed:"):
            export_html(Path("notebook.py"))


def test_export_md_error_raises():
    with patch(
        "marimo_md_export.export._run_with_visible_output",
        return_value=_failed_result("md fail"),
    ):
        with pytest.raises(RuntimeError, match="marimo export md failed:"):
            export_md(Path("notebook.py"))


def test_export_html_timeout_raises():
    with patch(
        "marimo_md_export.export._run_with_visible_output",
        side_effect=subprocess.TimeoutExpired(cmd="marimo", timeout=10),
    ):
        with pytest.raises(RuntimeError, match="timed out"):
            export_html(Path("notebook.py"), timeout=10)


def test_export_md_timeout_raises():
    with patch(
        "marimo_md_export.export._run_with_visible_output",
        side_effect=subprocess.TimeoutExpired(cmd="marimo", timeout=10),
    ):
        with pytest.raises(RuntimeError, match="timed out"):
            export_md(Path("notebook.py"), timeout=10)


class TestRunWithVisibleOutput:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}

    def test_success(self):
        result = _run_with_visible_output(
            [sys.executable, "-c", "pass"], env=self.env, timeout=10
        )
        assert result.returncode == 0

    def test_stderr_captured(self):
        result = _run_with_visible_output(
            [sys.executable, "-c", "import sys; print('err', file=sys.stderr)"],
            env=self.env,
            timeout=10,
        )
        assert result.returncode == 0
        assert "err" in result.stderr

    def test_nonzero_exit_code(self):
        result = _run_with_visible_output(
            [sys.executable, "-c", "import sys; sys.exit(42)"],
            env=self.env,
            timeout=10,
        )
        assert result.returncode == 42

    def test_timeout(self):
        with pytest.raises(subprocess.TimeoutExpired):
            _run_with_visible_output(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                env=self.env,
                timeout=1,
            )


class TestRewriteFrontmatter:
    def _wrap(self, inner: str, *, after: str = "") -> str:
        return f"---\n{inner}\n---\n{after}"

    def test_removes_header_block_scalar(self):
        md = self._wrap(
            "title: My Notebook\nmarimo-version: 0.23.3\nheader: |-\n  # /// script\n  # ///",
            after="Content here",
        )
        result = rewrite_frontmatter(md)
        assert "header:" not in result
        assert "title: My Notebook" in result
        assert "marimo-version: 0.23.3" in result
        assert "Content here" in result

    def test_removes_header_folded_scalar(self):
        md = self._wrap(
            "title: Test\nheader: >\n  some long\n  header text",
            after="Body",
        )
        result = rewrite_frontmatter(md)
        assert "header:" not in result
        assert "title: Test" in result
        assert "Body" in result

    def test_removes_header_plain_value(self):
        md = self._wrap("title: Test\nheader: some-value", after="Body")
        result = rewrite_frontmatter(md)
        assert "header" not in result
        assert "title: Test" in result
        assert "Body" in result

    def test_removes_header_empty_value(self):
        md = self._wrap("title: Test\nheader:", after="Body")
        result = rewrite_frontmatter(md)
        assert "header" not in result
        assert "title: Test" in result

    def test_drops_frontmatter_if_only_title_remains(self):
        md = self._wrap("title: Test\nheader: |-\n  line1\n  line2", after="Body")
        result = rewrite_frontmatter(md)
        assert result.startswith("---\n")
        assert "title: Test" in result
        assert "header" not in result

    def test_drops_frontmatter_if_empty_after_removal(self):
        md = self._wrap("header: |-\n  line1\n  line2", after="Body")
        result = rewrite_frontmatter(md)
        assert not result.startswith("---")
        assert result.startswith("Body")

    def test_no_header_key_returns_unchanged(self):
        md = self._wrap("title: Test\nmarimo-version: 0.1", after="Content")
        result = rewrite_frontmatter(md)
        assert result == md

    def test_no_frontmatter_returns_unchanged(self):
        md = "Just content\nNo frontmatter"
        result = rewrite_frontmatter(md)
        assert result == md

    def test_unclosed_frontmatter_returns_unchanged(self):
        md = "---\ntitle: Test\nContent without closing"
        result = rewrite_frontmatter(md)
        assert result == md


# The frontmatter marimo 0.26.0 writes for a notebook with a script block.
_MARIMO_FRONTMATTER = """\
---
title: Example notebook
marimo-version: 0.26.0
header: |-
  # /// script
  # requires-python = ">=3.12"
  # dependencies = [
  #     "marimo",
  # ]
{extra}  # ///
---

# Example notebook
"""


class TestFrontmatterFromScriptBlock:
    def _md(self, *toml_lines: str) -> str:
        extra = "".join(f"  # {line}".rstrip() + "\n" for line in toml_lines)
        return _MARIMO_FRONTMATTER.format(extra=extra)

    def test_without_table_only_strips_header(self):
        assert rewrite_frontmatter(self._md()) == (
            "---\ntitle: Example notebook\nmarimo-version: 0.26.0\n---\n"
            "\n# Example notebook\n"
        )

    def test_merges_table_after_marimo_keys(self):
        md = self._md(
            "",
            "[tool.marimo-md-export.frontmatter]",
            'icon = "lucide/square-terminal"',
            'hide = ["toc"]',
        )
        assert rewrite_frontmatter(md) == (
            "---\ntitle: Example notebook\nmarimo-version: 0.26.0\n"
            "icon: lucide/square-terminal\nhide:\n- toc\n---\n"
            "\n# Example notebook\n"
        )

    def test_table_overrides_marimo_keys(self):
        md = self._md(
            "[tool.marimo-md-export.frontmatter]", 'title = "Quickstart: command line"'
        )
        result = rewrite_frontmatter(md)
        assert "title: 'Quickstart: command line'\n" in result
        assert "Example notebook\n---" not in result

    def test_ignores_other_tool_tables(self):
        md = self._md("[tool.other]", 'icon = "x"')
        assert "icon" not in rewrite_frontmatter(md)

    def test_invalid_toml_raises(self):
        with pytest.raises(ValueError, match="Invalid TOML"):
            rewrite_frontmatter(self._md("[tool.marimo-md-export.frontmatter"))

    def test_non_table_raises(self):
        with pytest.raises(ValueError, match="must be a table"):
            rewrite_frontmatter(self._md('tool.marimo-md-export.frontmatter = "x"'))


def test_export_html_sets_no_js_env():
    """The no-JS flag is what makes mo.md() emit markdown rather than HTML."""
    captured = {}

    def _fake(cmd, *, env, timeout):
        captured.update(env)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    with patch("marimo_md_export.export._run_with_visible_output", side_effect=_fake):
        export_html(Path("notebook.py"))

    assert captured["MARIMO_NO_JS"] == "true"
    assert captured["MPLBACKEND"] == "Agg"


def test_export_md_does_not_set_no_js_env():
    """The markdown export does not execute the notebook, so the flag is moot."""
    captured = {}

    def _fake(cmd, *, env, timeout):
        captured.update(env)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    with patch("marimo_md_export.export._run_with_visible_output", side_effect=_fake):
        export_md(Path("notebook.py"))

    assert "MARIMO_NO_JS" not in captured

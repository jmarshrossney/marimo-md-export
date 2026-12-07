import os
import subprocess
import sys
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import pytest

from marimo_md_export.export import (
    _run_with_visible_output,
    export_html,
    export_md,
    read_script_config,
    rewrite_frontmatter,
)


def _failed_result(
    stderr: str = "error", returncode: int = 2
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=["marimo"], returncode=returncode, stdout="", stderr=stderr
    )


def test_export_html_error_raises():
    with (
        patch(
            "marimo_md_export.export._run_with_visible_output",
            return_value=_failed_result("something went wrong"),
        ),
        pytest.raises(RuntimeError, match="marimo export html failed:"),
    ):
        export_html(Path("notebook.py"))


def _cell_errors_result(cmd, **kwargs) -> subprocess.CompletedProcess[str]:
    """Mimic marimo when a cell raises: write the file, then exit 1."""
    Path(cmd[cmd.index("-o") + 1]).write_text("<html></html>")
    return _failed_result(
        "Error: Export was successful, but some cells failed to execute.",
        returncode=1,
    )


def test_export_html_cell_errors_return_html():
    with patch(
        "marimo_md_export.export._run_with_visible_output",
        side_effect=_cell_errors_result,
    ):
        assert export_html(Path("notebook.py")) == b"<html></html>"


def test_export_md_error_raises():
    with (
        patch(
            "marimo_md_export.export._run_with_visible_output",
            return_value=_failed_result("md fail"),
        ),
        pytest.raises(RuntimeError, match="marimo export md failed:"),
    ):
        export_md(Path("notebook.py"))


def test_export_html_timeout_raises():
    with (
        patch(
            "marimo_md_export.export._run_with_visible_output",
            side_effect=subprocess.TimeoutExpired(cmd="marimo", timeout=10),
        ),
        pytest.raises(RuntimeError, match="timed out"),
    ):
        export_html(Path("notebook.py"), timeout=10)


def test_export_md_timeout_raises():
    with (
        patch(
            "marimo_md_export.export._run_with_visible_output",
            side_effect=subprocess.TimeoutExpired(cmd="marimo", timeout=10),
        ),
        pytest.raises(RuntimeError, match="timed out"),
    ):
        export_md(Path("notebook.py"), timeout=10)


def _snapshot_path(notebook: Path) -> Path:
    return notebook.parent / "__marimo__" / "session" / f"{notebook.name}.json"


def _overwriting_snapshot(cmd, **kwargs) -> subprocess.CompletedProcess[str]:
    """Mimic marimo: write the HTML and overwrite the session snapshot."""
    notebook = Path(cmd[3])
    _snapshot_path(notebook).parent.mkdir(parents=True, exist_ok=True)
    _snapshot_path(notebook).write_text("overwritten")
    Path(cmd[cmd.index("-o") + 1]).write_text("<html></html>")
    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


class TestExportHtmlSessionSnapshot:
    """Issue #54: exporting must not change a snapshot that already exists."""

    def test_existing_snapshot_restored(self, tmp_path):
        notebook = tmp_path / "notebook.py"
        _snapshot_path(notebook).parent.mkdir(parents=True)
        _snapshot_path(notebook).write_text("committed")
        with patch(
            "marimo_md_export.export._run_with_visible_output",
            side_effect=_overwriting_snapshot,
        ):
            export_html(notebook)
        assert _snapshot_path(notebook).read_text() == "committed"

    def test_existing_snapshot_restored_on_failure(self, tmp_path):
        notebook = tmp_path / "notebook.py"
        _snapshot_path(notebook).parent.mkdir(parents=True)
        _snapshot_path(notebook).write_text("committed")

        def fail(cmd, **kwargs):
            _overwriting_snapshot(cmd)
            raise subprocess.TimeoutExpired(cmd="marimo", timeout=1)

        with (
            patch("marimo_md_export.export._run_with_visible_output", side_effect=fail),
            pytest.raises(RuntimeError, match="timed out"),
        ):
            export_html(notebook, timeout=1)
        assert _snapshot_path(notebook).read_text() == "committed"

    def test_new_snapshot_left_as_written(self, tmp_path):
        notebook = tmp_path / "notebook.py"
        with patch(
            "marimo_md_export.export._run_with_visible_output",
            side_effect=_overwriting_snapshot,
        ):
            export_html(notebook)
        assert _snapshot_path(notebook).read_text() == "overwritten"


class TestRunWithVisibleOutput:
    env: ClassVar[dict[str, str]] = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}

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

    def test_missing_executable_raises(self):
        with pytest.raises(RuntimeError, match="not found on PATH"):
            _run_with_visible_output(
                ["marimo-md-export-no-such-command"], env=self.env, timeout=10
            )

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
  # ///
---

# Example notebook
"""


class TestMergeFrontmatter:
    def test_without_extra_only_strips_header(self):
        assert rewrite_frontmatter(_MARIMO_FRONTMATTER) == (
            "---\ntitle: Example notebook\nmarimo-version: 0.26.0\n---\n"
            "\n# Example notebook\n"
        )

    def test_merges_extra_after_marimo_keys(self):
        extra = {"icon": "lucide/square-terminal", "hide": ["toc"]}
        assert rewrite_frontmatter(_MARIMO_FRONTMATTER, extra) == (
            "---\ntitle: Example notebook\nmarimo-version: 0.26.0\n"
            "icon: lucide/square-terminal\nhide:\n- toc\n---\n"
            "\n# Example notebook\n"
        )

    def test_extra_overrides_marimo_keys(self):
        extra = {"title": "Quickstart: command line"}
        result = rewrite_frontmatter(_MARIMO_FRONTMATTER, extra)
        assert "title: 'Quickstart: command line'\n" in result
        assert "Example notebook\n---" not in result

    def test_merges_extra_without_header_key(self):
        md = "---\ntitle: Test\n---\nBody"
        assert rewrite_frontmatter(md, {"icon": "x"}) == (
            "---\ntitle: Test\nicon: x\n---\nBody"
        )


_NOTEBOOK_HEAD = """\
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "marimo",
# ]
{extra}# ///

import marimo
"""


class TestReadScriptConfig:
    def _source(self, *toml_lines: str) -> str:
        extra = "".join(f"# {line}".rstrip() + "\n" for line in toml_lines)
        return _NOTEBOOK_HEAD.format(extra=extra)

    def test_no_script_block(self):
        assert read_script_config("import marimo\n") == {}

    def test_no_table(self):
        assert read_script_config(self._source()) == {}

    def test_reads_output_and_frontmatter(self):
        source = self._source(
            "",
            "[tool.marimo-md-export]",
            'output = "docs/recipes/pipeline-101.md"',
            "",
            "[tool.marimo-md-export.frontmatter]",
            'hide = ["toc"]',
        )
        assert read_script_config(source) == {
            "output": "docs/recipes/pipeline-101.md",
            "frontmatter": {"hide": ["toc"]},
        }

    def test_ignores_other_tool_tables(self):
        assert read_script_config(self._source("[tool.other]", 'output = "x"')) == {}

    def test_ignores_other_block_types(self):
        source = "# /// other\n# [tool.marimo-md-export]\n# output = 'x'\n# ///\n"
        assert read_script_config(source) == {}

    def test_invalid_toml_raises(self):
        with pytest.raises(ValueError, match="Invalid TOML"):
            read_script_config(self._source("[tool.marimo-md-export"))

    def test_non_table_raises(self):
        with pytest.raises(ValueError, match=r"\[tool.marimo-md-export\] must be"):
            read_script_config(self._source('tool.marimo-md-export = "x"'))

    def test_non_table_frontmatter_raises(self):
        with pytest.raises(ValueError, match="frontmatter\\] must be a table"):
            read_script_config(self._source('tool.marimo-md-export.frontmatter = "x"'))

    def test_removed_allow_errors_raises(self):
        with pytest.raises(ValueError, match="allow-errors was removed"):
            read_script_config(
                self._source("tool.marimo-md-export.allow-errors = true")
            )

    def test_non_string_output_raises(self):
        with pytest.raises(ValueError, match="output must be a string"):
            read_script_config(self._source("tool.marimo-md-export.output = 1"))

    def test_reads_export_options(self):
        source = self._source(
            "[tool.marimo-md-export]",
            'assets-dir = "assets"',
            'overflow = "scroll"',
            "timeout = 300",
            'marimo-args = ["--n", "10"]',
        )
        assert read_script_config(source) == {
            "assets-dir": "assets",
            "overflow": "scroll",
            "timeout": 300,
            "marimo-args": ["--n", "10"],
        }

    def test_unknown_key_raises(self):
        with pytest.raises(ValueError, match="unknown key 'overlow'"):
            read_script_config(self._source('tool.marimo-md-export.overlow = "x"'))

    @pytest.mark.parametrize(
        ("line", "message"),
        [
            ('overflow = "hidden"', "overflow must be 'wrap' or 'scroll'"),
            ("overflow = 1", "overflow must be a string"),
            ('timeout = "60"', "timeout must be an integer"),
            ("timeout = true", "timeout must be an integer"),
            ("timeout = 0", "timeout must be positive"),
            ('marimo-args = "--n 10"', "marimo-args must be a list"),
            ("marimo-args = [10]", "marimo-args must be a list of strings"),
            ("assets-dir = 1", "assets-dir must be a string"),
        ],
    )
    def test_invalid_export_option_raises(self, line, message):
        with pytest.raises(ValueError, match=message):
            read_script_config(self._source("[tool.marimo-md-export]", line))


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


@pytest.mark.parametrize("export", [export_html, export_md])
@pytest.mark.parametrize(
    ("sandbox", "prefix"),
    [
        # Looked up on PATH, so the notebook runs in the caller's environment.
        (False, ["marimo"]),
        # The notebook runs in a sandbox either way, so this tool's own marimo.
        (True, [sys.executable, "-m", "marimo"]),
    ],
)
def test_marimo_command(export, sandbox, prefix):
    captured = []

    def _fake(cmd, *, env, timeout):
        captured.extend(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    with patch("marimo_md_export.export._run_with_visible_output", side_effect=_fake):
        export(Path("notebook.py"), sandbox=sandbox)

    assert captured[: len(prefix)] == prefix

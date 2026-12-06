import sys

import pytest


def test_version_exported():
    import importlib.metadata

    import marimo_md_export

    assert marimo_md_export.__version__ == importlib.metadata.version(
        "marimo-md-export"
    )


def test_init_main(monkeypatch):
    from marimo_md_export import main

    monkeypatch.setattr(sys, "argv", ["marimo_md_export", "--help"])
    with pytest.raises(SystemExit) as exc_info:
        main()
    assert exc_info.value.code == 0


def test_main_module():
    # Use runpy to execute __main__.py with __name__ == "__main__"
    import runpy

    # Patch sys.argv for the --help argument
    original_argv = sys.argv
    sys.argv = ["marimo_md_export", "--help"]
    try:
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_module("marimo_md_export", run_name="__main__")
        assert exc_info.value.code == 0
    finally:
        sys.argv = original_argv

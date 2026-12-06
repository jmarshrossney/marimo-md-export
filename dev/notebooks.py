# /// script
# requires-python = ">=3.12"
# dependencies = ["packaging>=24.0"]
# ///
"""Find, create, run, export and pin this project's marimo notebooks.

The justfile's notebook recipes are thin wrappers around the subcommands here.
Run it with `uv run --script dev/notebooks.py`, so that `packaging` comes from
the metadata above rather than the project environment. The template maintains
this file, so `copier update` conflicts with local edits to it.

A notebook is any `.py` file outside `src/`, `tests/` and `docs/` with a line
starting `app = marimo.App(`. Candidates come from git, which skips `.venv` and
anything ignored, so a git repository is required.
"""

import argparse
import re
import subprocess
import sys
import tempfile
import textwrap
import tomllib
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import IO, Any, NoReturn

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

EXCLUDED = ("src/", "tests/", "docs/")
APP_LINE = re.compile(r"^app = marimo\.App\(", re.MULTILINE)
METADATA = re.compile(
    r"(?m)^# /// script$\s(?P<content>(^#(| .*)$\s)+)^# ///$",
)
# 0.11.0rc2 is the first to fail the export when a cell raises, unless the cell
# is marked `# @raises`, which makes the docs build the execution gate for
# notebooks with a page. Naming the pre-release lets uv pick it; it is exempt
# from the project's `exclude-newer` cutoff, so a new release is usable the day
# it lands.
EXPORTER = Requirement("marimo-md-export>=0.11.0rc2")

# Indented, so that this file does not itself contain an `app = marimo.App(`
# line and so is never taken for a notebook.
NOTEBOOK = '''\
    # /// script
    # requires-python = "{python}"
    # dependencies = [
    #     "marimo>={marimo}",
    #     "{package}",
    # ]{output}
    # ///
    # ruff: noqa: B018, E501, F841, RUF001, RUF003, RUF100

    import marimo

    __generated_with = "{marimo}"
    app = marimo.App(width="medium")


    @app.cell(hide_code=True)
    def _(mo):
        mo.md("""
        # {title}
        """)


    @app.cell
    def _():
        import marimo as mo

        return (mo,)


    if __name__ == "__main__":
        app.run()
'''


def fail(message: str) -> NoReturn:
    """Print `message` to stderr and exit with status 1."""
    sys.exit(message)


def project() -> dict[str, Any]:
    """Return the `[project]` table of `pyproject.toml`."""
    with open("pyproject.toml", "rb") as f:
        return tomllib.load(f)["project"]


def git(*args: str) -> list[str]:
    """Return the output of a git command given `-z`, split at the NULs."""
    out = subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True
    ).stdout
    return [line for line in out.split("\0") if line]


def all_notebooks() -> list[str]:
    """Return every notebook's path, sorted."""
    candidates = git(
        "ls-files",
        "-z",
        "--cached",
        "--others",
        "--exclude-standard",
        "--",
        "*.py",
        *(f":(exclude){d}" for d in EXCLUDED),
    )
    return sorted(
        p
        for p in set(candidates)
        if Path(p).is_file()
        and APP_LINE.search(Path(p).read_text(encoding="utf-8", errors="replace"))
    )


def notebooks(paths: list[str]) -> list[str]:
    """Return the given paths, each checked to be a notebook, or all if none."""
    found = all_notebooks()
    if not paths:
        return found
    result = []
    for p in paths:
        p = p.removeprefix("./")
        if p not in found:
            fail(f"not a marimo notebook: {p}; found: {' '.join(found)}")
        result.append(p)
    return result


def call(command: list[str], stdin: int | IO[Any] | None = None) -> int:
    """Run a command to completion, leaving Ctrl-C to it, and return its status."""
    with subprocess.Popen(command, stdin=stdin) as proc:
        while True:
            try:
                return proc.wait()
            except KeyboardInterrupt:
                pass


def metadata(notebook: str) -> dict[str, Any]:
    """Return a notebook's inline script metadata, parsed."""
    block = METADATA.search(Path(notebook).read_text(encoding="utf-8"))
    if block is None:
        fail(f"{notebook}: no inline script metadata (# /// script)")
    try:
        return tomllib.loads(
            "".join(
                line[2:] if line.startswith("# ") else line[1:]
                for line in block["content"].splitlines(keepends=True)
            )
        )
    except tomllib.TOMLDecodeError as e:
        fail(f"{notebook}: invalid inline script metadata: {e}")


def run(
    notebook: str,
    command: list[str],
    extra: list[str] | None = None,
    stdin: int | None = None,
    uncapped: list[str] | None = None,
) -> int:
    """Run `command` in the environment a notebook's script metadata declares.

    This package is dropped from the metadata's requirements and installed from
    the working tree instead, with whatever extras the metadata asks of it: the
    metadata names a published copy, which may not exist yet or be unreachable.
    `--isolated` keeps the project's `.venv` out, so a dependency missing from
    the metadata fails here too. `[tool.uv.sources]` in the metadata is not
    carried over. `extra` packages are added with `--with`, except this one,
    which the working tree already provides. `uncapped` packages are exempt
    from the `exclude-newer` cutoff.
    """
    meta = metadata(notebook)
    own = canonicalize_name(project()["name"])
    extra = [e for e in extra or [] if canonicalize_name(Requirement(e).name) != own]
    extras: set[str] = set()
    requirements = []
    for dep in meta.get("dependencies", []):
        req = Requirement(dep)
        if canonicalize_name(req.name) == own:
            extras |= req.extras
        else:
            requirements.append(dep)
    editable = f".[{','.join(sorted(extras))}]" if extras else "."

    with tempfile.TemporaryDirectory() as tmp:
        reqs = Path(tmp, "requirements.txt")
        reqs.write_text("".join(f"{r}\n" for r in requirements), encoding="utf-8")
        return call(
            [
                "uv",
                "run",
                "--quiet",
                "--isolated",
                "--no-project",
                "--with-requirements",
                str(reqs),
                "--with-editable",
                editable,
                *(f"--with={e}" for e in extra),
                *(f"--exclude-newer-package={u}=false" for u in uncapped or []),
                *command,
            ],
            stdin=stdin,
        )


def script(path: str) -> None:
    """Run a notebook as a script, against the working tree.

    There is no way to run them all: a notebook with a page is run by `export`,
    and one without is run by hand, as it may be expensive.
    """
    (p,) = notebooks([path])
    sys.exit(run(p, ["python", p]))


def edit(path: str) -> None:
    """Open a notebook in marimo, against the working tree."""
    (p,) = notebooks([path])
    sys.exit(run(p, ["marimo", "edit", "--no-sandbox", p]))


def requirement(release: str, repo: str) -> str:
    """Return how a new notebook's metadata names this package.

    As a reader installs it, never by path: `run` swaps in the working tree.
    For `pypi`, the floor is the current major.minor, which a reader can install
    only once it is published; for `github`, the current version's tag, which
    `pins` moves at each release; for `none`, main, as the docs track.
    """
    meta = project()
    name, version = meta["name"], meta["version"]
    if release == "pypi":
        major, minor = Version(version).release[:2]
        return f"{name}>={major}.{minor}"
    url = f"{name} @ git+https://github.com/{repo}"
    return f"{url}@v{version}" if release == "github" else url


def new(path: str, release: str, repo: str, docs: bool) -> None:
    """Create a notebook with script metadata and the ruff exemptions.

    With `docs`, the metadata also declares the notebook's page,
    `docs/<path>.md`, which can be edited to anywhere under `docs/`.
    """
    p = path.removeprefix("./")
    if not p.endswith(".py"):
        fail(f"a notebook path ends in .py: {p}")
    if re.search(r"\s", p):
        fail(f"a notebook path has no whitespace: {p}")
    if Path(p).exists():
        fail(f"{p} already exists")
    if p.startswith(EXCLUDED):
        fail(f"notebooks cannot live in src/, tests/ or docs/: {p}")

    marimo = subprocess.run(
        ["marimo", "--version"], check=True, capture_output=True, text=True
    ).stdout.strip()
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(
        textwrap.dedent(NOTEBOOK).format(
            python=project()["requires-python"],
            marimo=marimo,
            package=requirement(release, repo),
            title=Path(p).stem,
            output=(
                "\n#\n# [tool.marimo-md-export]\n"
                f'# output = "docs/{p.removesuffix(".py")}.md"'
                if docs
                else ""
            ),
        ),
        encoding="utf-8",
    )
    # Into whatever form the installed marimo and ruff consider canonical.
    subprocess.run(["marimo", "check", "--fix", p], capture_output=True)
    subprocess.run(["ruff", "format", "--quiet", p], check=True)
    print(f"created {p}; open it with: just edit {p}")


def declared_page(notebook: str) -> str | None:
    """Return the page a notebook declares, or None if it declares none.

    The page is `output` under `[tool.marimo-md-export]` in its script metadata,
    a path from the project root, as marimo-md-export resolves it against the
    working directory. It must be a `.md` file under `docs/`.
    """
    config = metadata(notebook).get("tool", {}).get("marimo-md-export", {})
    out = config.get("output") if isinstance(config, dict) else None
    if out is None:
        return None
    parts = PurePosixPath(out).parts if isinstance(out, str) else ()
    if (
        not isinstance(out, str)
        or not out.endswith(".md")
        or len(parts) < 2
        or parts[0] != "docs"
        or ".." in parts
    ):
        fail(
            f"{notebook}: [tool.marimo-md-export] output = {out!r} must be a "
            "relative path under docs/ ending in .md, without '..'"
        )
    return str(PurePosixPath(*parts))


def export(paths: list[str]) -> None:
    """Export notebooks to Markdown with their rendered outputs.

    Each given notebook must declare its page. Every declared page is checked
    before any is exported, not only the given notebooks', so that two cannot
    claim one file. A tracked file is never overwritten: it is hand-written.
    The page is passed to marimo-md-export explicitly, which then ignores the
    notebook's `output`. A cell that raises fails the export, unless it is
    marked `# @raises`, and so does a marked cell that does not raise.
    """
    selected = notebooks(paths)
    targets = {p: declared_page(p) for p in all_notebooks()}
    for p in selected:
        if targets[p] is None:
            fail(
                f"{p}: declare its page with output = "
                f'"docs/{p.removesuffix(".py")}.md", or another .md under docs/, '
                "under [tool.marimo-md-export] in its script metadata"
            )
    declared = {p: out for p, out in targets.items() if out is not None}
    tracked = set(git("ls-files", "-z"))
    for p, out in declared.items():
        if out in tracked:
            fail(f"{p} would overwrite {out}, which is tracked")
    if dup := sorted(t for t, n in Counter(declared.values()).items() if n > 1):
        fail(f"notebooks export to the same file: {' '.join(dup)}")

    for p in selected:
        out = declared[p]
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        command = ["marimo-md-export", p, out]
        extra, uncapped = [str(EXPORTER)], [EXPORTER.name]
        if status := run(p, command, extra, subprocess.DEVNULL, uncapped):
            sys.exit(status)
        if subprocess.run(["git", "check-ignore", "-q", "--", out]).returncode:
            print(f"warning: {out} is not gitignored", file=sys.stderr)


def pins(mode: str, version: str, repo: str) -> None:
    """Pin every notebook to the release tag `v<version>`, or list those that aren't.

    With `write`, sets the tag on every requirement in a notebook's script
    metadata that names `repo`, adding one if it has none; with `check`, prints
    the notebooks where any such tag is not `v<version>`. Only the metadata is
    touched, never a link to the repository in a cell.
    """
    owner, name = repo.split("/")
    url = re.compile(
        rf"(github\.com/{re.escape(owner)}/{re.escape(name)}(?:\.git)?)"
        r"(@[^\"#\s]*)?(?=[\"#])",
        re.IGNORECASE,
    )
    pin = f"@v{version}"
    for path in all_notebooks():
        lines = Path(path).read_text(encoding="utf-8").splitlines(keepends=True)
        block, stale = False, False
        for i, line in enumerate(lines):
            if line.rstrip("\n") == "# /// script":
                block = True
            elif line.rstrip("\n") == "# ///":
                break
            elif block:
                stale |= any(m[2] != pin for m in url.finditer(line))
                lines[i] = url.sub(lambda m: m[1] + pin, line)
        if mode == "write":
            Path(path).write_text("".join(lines), encoding="utf-8")
        elif stale:
            print(path)


def main() -> None:
    """Parse the command line and dispatch to a subcommand."""
    parser = argparse.ArgumentParser(description="Manage marimo notebooks.")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p = sub.add_parser("paths", help="print the given notebooks, or all if none")
    p.add_argument("paths", nargs="*")
    p = sub.add_parser(
        "script", help="run a notebook as a script against the working tree"
    )
    p.add_argument("path")
    p = sub.add_parser(
        "edit", help="open a notebook in marimo against the working tree"
    )
    p.add_argument("path")
    p = sub.add_parser("run", help="run a command in a notebook's environment")
    p.add_argument("notebook")
    p.add_argument("--with", dest="extra", action="append", default=[])
    p.add_argument("command", nargs="+")
    p = sub.add_parser("new", help="create a notebook")
    p.add_argument("path")
    p.add_argument("--release", choices=["pypi", "github", "none"], required=True)
    p.add_argument("--repo", required=True, help="OWNER/NAME")
    p.add_argument("--docs", action="store_true", help="declare the page it exports to")
    p = sub.add_parser("export", help="export notebooks to Markdown, all if none")
    p.add_argument("paths", nargs="*")
    p = sub.add_parser("pins", help="pin notebooks to a release tag")
    p.add_argument("mode", choices=["check", "write"])
    p.add_argument("version")
    p.add_argument("--repo", required=True, help="OWNER/NAME")

    args = parser.parse_args()
    match args.subcommand:
        case "paths":
            for path in notebooks(args.paths):
                print(path)
        case "script":
            script(args.path)
        case "edit":
            edit(args.path)
        case "run":
            sys.exit(run(args.notebook, args.command, args.extra))
        case "new":
            new(args.path, args.release, args.repo, args.docs)
        case "export":
            export(args.paths)
        case "pins":
            pins(args.mode, args.version, args.repo)


if __name__ == "__main__":
    main()

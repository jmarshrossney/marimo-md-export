# /// script
# requires-python = ">=3.12"
# dependencies = ["packaging>=24.0"]
# ///
"""Find, create, run, export and pin this project's marimo notebooks, and sync sources.

The justfile's notebook recipes are thin wrappers around the subcommands here.
Run it with `uv run --script dev/notebooks.py`, so that `packaging` comes from
the metadata above rather than the project environment. The template maintains
this file, so `copier update` conflicts with local edits to it.

A notebook is any `.py` file outside `src/`, `tests/` and `docs/` with a line
starting `app = marimo.App(`. Candidates come from git, which skips `.venv` and
anything ignored, so a git repository is required.
"""

import argparse
import json
import re
import subprocess
import sys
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
# 0.11.0 fails the export when a cell raises, unless the cell is marked
# `# @raises`, which makes the docs build the execution gate for notebooks with
# a page; and it reads export options such as `overflow` from
# `[tool.marimo-md-export]`, so each notebook sets its own. A stable floor keeps
# uv off later pre-releases, which naming one would allow. It is exempt from
# the project's `exclude-newer` cutoff, so a new release is usable the day it
# lands.
EXPORTER = Requirement("marimo-md-export>=0.11.0")

# Indented, so that this file does not itself contain an `app = marimo.App(`
# line and so is never taken for a notebook.
#
# A file-level ruff noqa line below the script metadata exempts each notebook
# from rules that do not fit one; a path pattern in pyproject.toml would also
# exempt the helpers beside it.
#   B018     a bare trailing expression is a cell's output.
#   E501     ruff cannot rewrap prose in mo.md(), and a line-level noqa
#            comment flip-flops between marimo and ruff format.
#   F841     exploratory cells leave unused variables.
#   RUF001/3 prose has en dashes and Greek letters.
#   RUF100   codes a notebook does not trigger yet are neither reported unused
#            nor stripped by `ruff check --fix`.
# If "PL" is ever selected, add PLC0415 (imports in cells).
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


def pyproject() -> dict[str, Any]:
    """Return `pyproject.toml`, parsed."""
    with open("pyproject.toml", "rb") as f:
        return tomllib.load(f)


def project() -> dict[str, Any]:
    """Return the `[project]` table of `pyproject.toml`."""
    return pyproject()["project"]


def uv_sources(table: dict[str, Any]) -> dict[str, tuple[str, Any]]:
    """Return the `[tool.uv.sources]` of a parsed TOML table, by canonical name."""
    sources = table.get("tool", {}).get("uv", {}).get("sources", {})
    return {canonicalize_name(name): (name, entry) for name, entry in sources.items()}


def git(*args: str) -> list[str]:
    """Return the output of a git command given `-z`, split at the NULs.

    Exits with git's own error if it fails, and says to run `git init` if the
    project is not a git repository yet.
    """
    out = subprocess.run(["git", *args], capture_output=True, text=True)
    if out.returncode:
        if "not a git repository" in out.stderr:
            fail(
                "not a git repository: the notebook recipes find notebooks "
                "through git, so run `git init` first"
            )
        fail(f"git {' '.join(args)} failed:\n{out.stderr.strip()}")
    return [line for line in out.stdout.split("\0") if line]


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


def with_extras(target: str, extras: set[str]) -> str:
    """Return `target` followed by `[extras]`, or alone if there are none."""
    return f"{target}[{','.join(sorted(extras))}]" if extras else target


def sourced(notebook: str, req: Requirement, source: Any) -> str:
    """Return a `uv run` option installing `req` from its `[tool.uv.sources]` entry.

    A git, url or path source becomes a direct-URL requirement, keeping the
    extras and marker of `req`; an editable path becomes `--with-editable`.
    A relative path is resolved against the notebook's directory, as uv does.
    Any other source, such as an index, cannot be written as a requirement.

    A git `tag` becomes `@<tag>`, which uv does not treat as the same source as
    `tag = ...`: if the project's own `[tool.uv.sources]` names the package
    with `tag`, uv reports conflicting URLs, listing one URL twice. Use `rev`
    there instead.
    """
    keys = set(source) if isinstance(source, dict) else set()
    refs = keys & {"rev", "tag", "branch"}
    if keys >= {"git"} and keys <= {"git", "subdirectory"} | refs and len(refs) < 2:
        url = "git+" + source["git"].removeprefix("git+")
        if refs:
            url += "@" + source[refs.pop()]
    elif keys >= {"url"} and keys <= {"url", "subdirectory"}:
        url = source["url"]
    elif keys >= {"path"} and keys <= {"path", "editable"}:
        path = (Path(notebook).parent / source["path"]).resolve()
        if source.get("editable"):
            if req.marker:
                fail(f"{notebook}: editable source for {req.name} has a marker")
            return f"--with-editable={with_extras(str(path), req.extras)}"
        url = path.as_uri()
    else:
        fail(
            f"{notebook}: [tool.uv.sources] {req.name} = {source!r} is not a "
            "single git, url or path source, so cannot be carried over"
        )
    if "subdirectory" in source:
        url += f"#subdirectory={source['subdirectory']}"
    marker = f" ; {req.marker}" if req.marker else ""
    return f"--with={with_extras(req.name, req.extras)} @ {url}{marker}"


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
    the metadata fails here too. The metadata's other `[tool.uv.sources]` are
    carried over by `sourced`. `extra` packages are added with `--with`, except
    this one, which the working tree already provides. `uncapped` packages are
    exempt from the `exclude-newer` cutoff.
    """
    meta = metadata(notebook)
    own = canonicalize_name(project()["name"])
    sources = {name: source for name, (_, source) in uv_sources(meta).items()}
    extras: set[str] = set()
    options = []
    for dep in meta.get("dependencies", []):
        req = Requirement(dep)
        name = canonicalize_name(req.name)
        if name == own:
            extras |= req.extras
        elif name in sources:
            options.append(sourced(notebook, req, sources[name]))
        else:
            options.append(f"--with={dep}")
    for e in extra or []:
        if canonicalize_name(Requirement(e).name) != own:
            options.append(f"--with={e}")

    return call(
        [
            "uv",
            "run",
            "--quiet",
            "--isolated",
            "--no-project",
            f"--with-editable={with_extras('.', extras)}",
            *options,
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


def requirement(release: str, repo: str, version: str | None = None) -> str:
    """Return how a notebook's metadata names this package.

    As a reader installs it, never by path: `run` swaps in the working tree.
    For `pypi`, the floor is the major.minor of `version`, which a reader can
    install only once it is published; for `github`, the tag of `version`,
    which `pins` moves at each release; for `none`, main, as the docs track.
    `version` defaults to the project's current version.
    """
    meta = project()
    name, current = meta["name"], version or meta["version"]
    if release == "pypi":
        major, minor = Version(current).release[:2]
        return f"{name}>={major}.{minor}"
    url = f"{name} @ git+https://github.com/{repo}"
    return f"{url}@v{current}" if release == "github" else url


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
    print(f"created {p}; open it with: just edit-notebook {p}")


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

    With no paths, exports every notebook that declares a page and names the
    rest on stderr: a notebook without a page is run only by hand. A given
    notebook must declare its page. Every declared page is checked before any
    is exported, not only the selected notebooks', so that two cannot claim one
    file. A tracked file is never overwritten: it is hand-written. The page is
    passed to marimo-md-export explicitly, which then ignores the notebook's
    `output`. A cell that raises fails the export, unless it is marked
    `# @raises`, and so does a marked cell that does not raise.
    """
    targets = {p: declared_page(p) for p in all_notebooks()}
    if paths:
        selected = notebooks(paths)
    else:
        selected = [p for p, out in targets.items() if out is not None]
        if pageless := [p for p, out in targets.items() if out is None]:
            print(f"not exported, no page: {' '.join(pageless)}", file=sys.stderr)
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


def pins(mode: str, version: str, release: str, repo: str) -> None:
    """Pin every notebook to the release `version`, or list those that aren't.

    For `github`, the pin is the tag `v<version>`; for `pypi`, a floor at the
    major.minor of `version`, since a notebook is tested only against the
    working tree, and so may use anything up to the release being made. The
    project's dependency is found by name, so a bare name, a URL under another
    owner or a floor in place of a tag is caught as well as a stale pin. With
    `write`, it is set to what `requirement` gives for `version`, keeping its
    extras and marker; with `check`, the notebooks where it differs are
    printed. Only the metadata is touched, never a link to the repository in a
    cell, and a notebook that does not depend on the project is left alone.
    """
    own = canonicalize_name(project()["name"])
    target = Requirement(requirement(release, repo, version))
    pin = f" @ {target.url}" if target.url else str(target.specifier)
    for path in all_notebooks():
        text = Path(path).read_text(encoding="utf-8")
        block = METADATA.search(text)
        if block is None:
            continue
        content = block["content"]
        for dep in metadata(path).get("dependencies", []):
            req = Requirement(dep)
            if canonicalize_name(req.name) != own:
                continue
            pinned = with_extras(req.name, req.extras) + pin
            if req.marker is not None:
                # Verbatim, since `str(req.marker)` double-quotes its strings.
                pinned += " ; " + dep.rsplit(";", 1)[1].strip()
            if pinned == dep:
                continue
            if mode == "check":
                print(path)
                break
            quoted = f'"{dep}"'
            if content.count(quoted) != 1:
                fail(f"{path}: cannot find {quoted} once in the script metadata")
            content = content.replace(quoted, f'"{pinned}"')
        if mode == "write" and content != block["content"]:
            text = (
                text[: block.start("content")] + content + text[block.end("content") :]
            )
            Path(path).write_text(text, encoding="utf-8")


def inline(value: Any) -> str:
    """Return `value` as an inline TOML value, on one line."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(inline(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {inline(v)}" for k, v in value.items()) + " }"
    fail(f"cannot write {value!r} as TOML")


def has_path(entry: Any) -> bool:
    """Return whether a `[tool.uv.sources]` entry is, or includes, a path source."""
    entries = entry if isinstance(entry, list) else [entry]
    return any(isinstance(e, dict) and "path" in e for e in entries)


def sources(mode: str) -> None:
    """Check, or make, notebook sources equal to the project's.

    Where a notebook's `[tool.uv.sources]` names a package that the project's
    also names, the entries must be equal: `run` installs the working tree with
    the project's sources and carries over the notebook's, and uv refuses two
    URLs for one package. A path source is skipped, since a notebook's is
    relative to the notebook and the project's to the root. With `check`, exits
    naming every notebook and package that differ; with `write`, copies the
    project's entry over the notebook's, which must be on one line.
    """
    ours = {
        name: entry
        for name, entry in uv_sources(pyproject()).items()
        if not has_path(entry[1])
    }
    stale = []
    for path in all_notebooks():
        theirs = uv_sources(metadata(path))
        names = [
            name
            for key, (name, entry) in theirs.items()
            if key in ours and not has_path(entry) and entry != ours[key][1]
        ]
        if not names:
            continue
        if mode == "check":
            stale.append(f"  {path}: {', '.join(names)}")
            continue
        text = Path(path).read_text(encoding="utf-8")
        block = METADATA.search(text)
        assert block is not None
        content = block["content"]
        for name in names:
            line = re.compile(rf"(?m)^# {re.escape(name)}\s*=.*$")
            if len(line.findall(content)) != 1:
                fail(f"{path}: cannot find [tool.uv.sources] {name} on one line")
            entry = ours[canonicalize_name(name)][1]
            new = f"# {name} = {inline(entry)}"
            content = line.sub(lambda _, new=new: new, content)
        Path(path).write_text(
            text[: block.start("content")] + content + text[block.end("content") :],
            encoding="utf-8",
        )
        if any(
            uv_sources(metadata(path))[canonicalize_name(n)][1]
            != ours[canonicalize_name(n)][1]
            for n in names
        ):
            fail(f"{path}: rewrote [tool.uv.sources], but it still differs")
        print(f"{path}: copied the project's source for {', '.join(names)}")
    if stale:
        fail(
            "notebook [tool.uv.sources] differ from the project's (run `just lint`, "
            "which copies the project's in):\n" + "\n".join(stale)
        )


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
    p = sub.add_parser(
        "export", help="export notebooks to Markdown, all with a page if none"
    )
    p.add_argument("paths", nargs="*")
    p = sub.add_parser("pins", help="pin notebooks to a release")
    p.add_argument("mode", choices=["check", "write"])
    p.add_argument("version")
    p.add_argument("--release", choices=["pypi", "github"], required=True)
    p.add_argument("--repo", required=True, help="OWNER/NAME")
    p = sub.add_parser(
        "sources", help="check or copy the project's [tool.uv.sources] into notebooks"
    )
    p.add_argument("mode", choices=["check", "write"])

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
            pins(args.mode, args.version, args.release, args.repo)
        case "sources":
            sources(args.mode)


if __name__ == "__main__":
    main()

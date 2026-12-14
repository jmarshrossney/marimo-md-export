# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Check a pull request's changelog line, and collect merged ones into CHANGELOG.md.

Each pull request body has a `## Changelog` section holding one line for users,
of one or two sentences and no link, or `none`, and an `## AI use` section. `check`
enforces the line's format in CI, and that the AI use section exists, whatever
it says; it also fails a pull request that edits CHANGELOG.md, which only `add`
writes, on `main`. `add` appends `- <line> ([#N](url))` for every merged pull request
not yet linked in the file, under a version heading, or a date heading in a
research project. `notes` prints a version's section, as its release notes; a
pre-release takes the section of the version it leads to.

The template maintains this file, so `copier update` conflicts with local edits
to it. It needs only the standard library; CI and the recipes run it with
`uv run --script`.
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, NoReturn

CHANGELOG = Path("CHANGELOG.md")
# The starter CHANGELOG.md is exactly this, so a file made by `add` matches it.
PREAMBLE: str = "# Changelog\n\n"
MAX_LENGTH = 300
SECTION = re.compile(r"(?im)^##[ \t]+changelog[ \t]*$")
AI_USE = re.compile(r"(?im)^##[ \t]+ai use[ \t]*$")
NEXT_HEADING = re.compile(r"(?m)^#{1,2}[ \t]")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# A full stop, question or exclamation mark ending the text, or followed by a
# space and a capital or a backtick: "e.g. this" and "v0.8.0" are not ends.
SENTENCE_END = re.compile(r"[.!?]+(?=$|\s+[A-Z`\"'])")
LINK = re.compile(
    r"https?://|www\.|\]\(|<[a-z]+:|(?:^|[\s(])(?:[\w.-]+/[\w.-]+)?#\d+\b",
    re.IGNORECASE,
)
LINKED = re.compile(r"\(\[#(\d+)\]\(")
RELEASE = re.compile(r"v?(\d+(?:\.\d+)*)")


def fail(message: str) -> NoReturn:
    """Print `message` to stderr and exit with status 1."""
    sys.exit(message)


def line_of(body: str) -> str | None:
    """Return the changelog line of a pull request body, with `\\n` line endings.

    GitHub stores a body edited in its web editor with `\\r\\n` endings, which
    the headings' `$` does not match: callers convert them first.

    Returns None for `none`. Exits with an error naming every way the
    `## Changelog` section breaks the format.
    """
    match = SECTION.search(body)
    if match is None:
        fail("no '## Changelog' section: add one, holding one line or 'none'")
    rest = body[match.end() :]
    end = NEXT_HEADING.search(rest)
    text = COMMENT.sub("", rest[: end.start()] if end else rest)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        fail("the '## Changelog' section is empty: write one line, or 'none'")
    errors = []
    if len(lines) > 1:
        errors.append(
            f"{len(lines)} lines, not one (the section runs to the next heading, "
            "so anything else goes under another)"
        )
    if any(re.match(r"[-*+]\s", line) for line in lines[1:]):
        errors.append("a second bullet")
    if any(line.startswith("#") for line in lines):
        errors.append("a heading")
    line = re.sub(r"^[-*+]\s+", "", lines[0])
    if len(lines) == 1 and line.rstrip(".").lower() == "none":
        return None
    whole = " ".join(lines)
    if LINK.search(whole):
        errors.append("a link or issue reference: the pull request links them")
    if len(line) > MAX_LENGTH:
        errors.append(f"{len(line)} characters, more than {MAX_LENGTH}")
    if (ends := len(SENTENCE_END.findall(whole))) > 2:
        errors.append(f"{ends} sentences, more than two")
    if re.match(r"breaking\b", line, re.IGNORECASE) and not line.startswith(
        "Breaking: "
    ):
        errors.append("a prefix other than 'Breaking: '")
    if errors:
        fail(
            "the '## Changelog' section must be one line of at most two "
            f"sentences, without links, or 'none'; it has {', '.join(errors)}"
        )
    return line


def check(body: str, base: str | None) -> None:
    """Check a pull request's body and, given its base, that it leaves CHANGELOG.md."""
    body = body.replace("\r\n", "\n")
    line = line_of(body)
    if not AI_USE.search(body):
        fail("no '## AI use' section: add one after '## Changelog'")
    if base is not None:
        changed = subprocess.run(
            ["git", "diff", "--name-only", base, "HEAD", "--", str(CHANGELOG)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if changed:
            fail(
                f"this pull request changes {CHANGELOG}, which is written on main "
                "by `just changelog` at release: put the line in the "
                "'## Changelog' section of its description instead"
            )
    print(f"changelog: {line}" if line else "changelog: none")


def heading(version: str | None) -> str:
    """Return the section heading for a version, or for today (UTC) if None.

    A pre-release, development or post release shares the section of its
    release segment, so `0.2.0rc1` and `0.2.0` are both `## 0.2.0`.
    """
    if version is None:
        return f"## {datetime.datetime.now(datetime.UTC).date().isoformat()}"
    match = RELEASE.match(version.strip())
    if match is None:
        fail(f"not a version: {version}")
    return f"## {match[1]}"


def merged(source: str | None) -> list[dict[str, Any]]:
    """Return the merged pull requests into main, from `gh` or a JSON file."""
    if source is not None:
        return json.loads(Path(source).read_text(encoding="utf-8"))
    out = subprocess.run(
        [
            "gh",
            "pr",
            "list",
            "--state=merged",
            "--base=main",
            "--limit=10000",
            "--json=number,url,body",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return json.loads(out)


def add(version: str | None, source: str | None) -> None:
    """Add every merged pull request not yet linked to CHANGELOG.md.

    Lines go under the heading for `version`, or for today if None, which is
    made newest-first if missing. A pull request whose section is `none` is
    skipped, and so is one without a section. Those are named if newer than
    the oldest that has one, since the format check should have stopped them,
    and only counted if older, from before the project took up the scheme.
    """
    text = CHANGELOG.read_text(encoding="utf-8") if CHANGELOG.exists() else PREAMBLE
    linked = {int(n) for n in LINKED.findall(text)}
    entries, missing, sectioned = [], [], set(linked)
    for pr in sorted(merged(source), key=lambda pr: pr["number"]):
        if pr["number"] in linked:
            continue
        body = (pr.get("body") or "").replace("\r\n", "\n")
        if not SECTION.search(body):
            missing.append(pr["number"])
            continue
        sectioned.add(pr["number"])
        try:
            line = line_of(body)
        except SystemExit as e:
            fail(f"#{pr['number']}: {e.code}; fix its description, then rerun")
        if line is not None:
            entries.append(f"- {line} ([#{pr['number']}]({pr['url']}))")
    oldest = min(sectioned, default=None)
    if late := [n for n in missing if oldest is not None and n > oldest]:
        skipped = " ".join(f"#{n}" for n in late)
        print(f"no '## Changelog' section, skipped: {skipped}", file=sys.stderr)
    if early := len(missing) - len(late):
        print(
            f"not counted, from before the '## Changelog' sections: {early} "
            "pull requests",
            file=sys.stderr,
        )
    if not entries:
        print("nothing to add")
        return

    title = heading(version)
    lines = text.splitlines()
    if title in lines:
        at = lines.index(title) + 1
        while at < len(lines) and not lines[at].startswith("## "):
            at += 1
        while lines[at - 1] == "":
            at -= 1
        lines[at:at] = entries
    else:
        at = next((i for i, x in enumerate(lines) if x.startswith("## ")), None)
        block = [title, "", *entries]
        if at is None:
            while lines and not lines[-1]:
                lines.pop()
            lines += ["", *block]
        else:
            lines[at:at] = [*block, ""]
    CHANGELOG.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    n = len(entries)
    print(f"added {n} line{'s' * (n != 1)} under '{title}' in {CHANGELOG}")


def notes(version: str) -> None:
    """Print the section of CHANGELOG.md for `version`, or fail if it has none."""
    title = heading(version)
    if not CHANGELOG.exists():
        fail(
            f"no {CHANGELOG}: run `just changelog {version}` on main, which "
            "creates it from the merged pull requests' '## Changelog' sections, "
            "and commit it"
        )
    lines = CHANGELOG.read_text(encoding="utf-8").splitlines()
    if title not in lines:
        fail(
            f"{CHANGELOG} has no '{title}' section: run `just changelog {version}` "
            "on main and commit it"
        )
    at = lines.index(title) + 1
    section = []
    while at < len(lines) and not lines[at].startswith("## "):
        section.append(lines[at])
        at += 1
    if not any(line.strip() for line in section):
        fail(f"the '{title}' section of {CHANGELOG} is empty")
    print("\n".join(section).strip("\n"))


def main() -> None:
    """Parse the command line and dispatch to a subcommand."""
    parser = argparse.ArgumentParser(description="Keep CHANGELOG.md.")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p = sub.add_parser("check", help="check a pull request's changelog line")
    p.add_argument(
        "--body-file", help="the pull request body; default: $PR_BODY, as CI sets"
    )
    p.add_argument("--base", help="fail if CHANGELOG.md differs from this commit")
    p = sub.add_parser("add", help="add merged pull requests to CHANGELOG.md")
    when = p.add_mutually_exclusive_group(required=True)
    when.add_argument("--version", help="the version whose section to add to")
    when.add_argument("--date", action="store_true", help="add under today's date")
    p.add_argument("--prs", help="a JSON list of merged pull requests, not gh's")
    p = sub.add_parser("notes", help="print a version's section")
    p.add_argument("version")

    args = parser.parse_args()
    match args.subcommand:
        case "check":
            if args.body_file is not None:
                body = Path(args.body_file).read_text(encoding="utf-8")
            elif "PR_BODY" in os.environ:
                body = os.environ["PR_BODY"]
            else:
                fail("give --body-file, or set PR_BODY")
            check(body, args.base)
        case "add":
            add(None if args.date else args.version, args.prs)
        case "notes":
            notes(args.version)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Find the last approved version of a spec, from the git tag that marks it.

The checks are deliberately pure: they take file paths and compare them.
Every bit of git knowledge lives here, so the checker stays trivially testable
and runs unchanged wherever it is called from.

A spec is tagged on approval as <spec-name>-spec-v<version>, so the history of
"what was approved" is in the repository rather than in a database somebody
has to maintain.

THE TRAP THIS GUARDS AGAINST
----------------------------
actions/checkout clones to depth 1 and fetches no tags. On a default CI setup
there are therefore no tags to find, and a naive implementation would report
"no baseline" and carry on — silently turning checks 3 and 8 off. A check that
did not run must never look like a check that passed, so a shallow or
tagless-but-not-empty repository is an ERROR here, not an absence.

Usage:
    baseline.py --spec <path> [--repo <dir>] [--out <path>] [--tag <name>] [--json]

Exit: 0 resolved, or genuinely no prior version · 2 could not tell which
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

# The artefact kind is a parameter, not a constant. Stage 1 approves a "spec"
# and tags payments-spec-v1.0; Stage 2 approves a "design" and tags
# payments-design-v1.0. Finding the newest approved tag is the same job either
# way, so the kind is passed in rather than baked in.
DEFAULT_KIND = "spec"


def tag_template(kind: str = DEFAULT_KIND) -> str:
    return "{name}-" + kind + "-v{version}"


def tag_re(kind: str = DEFAULT_KIND) -> re.Pattern:
    return re.compile(
        r"^(?P<spec>.+)-" + re.escape(kind) + r"-v(?P<major>\d+)\.(?P<minor>\d+)$")


TAG_TEMPLATE = tag_template()
TAG_RE = tag_re()


class GitProblem(Exception):
    """Something about the repository stops us answering reliably."""


@dataclass
class Resolution:
    spec_name: str
    tag: str | None
    version: str | None
    path: Path | None          # the extracted baseline file
    reason: str                # human-readable explanation, always set

    @property
    def found(self) -> bool:
        return self.path is not None


# ---------------------------------------------------------------- git


def git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise GitProblem(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def is_repo(repo: Path) -> bool:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-dir"],
                          capture_output=True).returncode == 0


def is_shallow(repo: Path) -> bool:
    return git(repo, "rev-parse", "--is-shallow-repository").strip() == "true"


def has_any_commit(repo: Path) -> bool:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True).returncode == 0


def spec_name_of(spec: Path) -> str:
    """Read the spec's own name out of its frontmatter."""
    for line in spec.read_text().splitlines()[:40]:
        m = re.match(r"^spec:\s*(\S+)", line)
        if m:
            return m.group(1).strip().strip('"\'')
    raise GitProblem(
        f"{spec} has no 'spec:' line in its frontmatter, so there is no way to "
        "know which tags belong to it")


def tags_for(repo: Path, spec_name: str,
             kind: str = DEFAULT_KIND) -> list[tuple[tuple[int, int], str]]:
    out = git(repo, "tag", "--list", f"{spec_name}-{kind}-v*")
    found = []
    rx = tag_re(kind)
    for tag in out.split():
        m = rx.match(tag)
        if m and m.group("spec") == spec_name:
            found.append(((int(m.group("major")), int(m.group("minor"))), tag))
    return sorted(found)


def file_at_tag(repo: Path, tag: str, rel_path: str) -> str | None:
    proc = subprocess.run(["git", "-C", str(repo), "show", f"{tag}:{rel_path}"],
                          capture_output=True, text=True)
    return proc.stdout if proc.returncode == 0 else None


# ---------------------------------------------------------------- resolve


def resolve(spec: Path, repo: Path | None = None, out: Path | None = None,
            tag_override: str | None = None) -> Resolution:
    spec = spec.resolve()
    repo = (repo or spec.parent).resolve()

    if not is_repo(repo):
        raise GitProblem(
            f"{repo} is not a git repository, so there is no approved history to "
            "compare against. Run the gate inside the project repository.")

    spec_name = spec_name_of(spec)

    if not has_any_commit(repo):
        return Resolution(spec_name, None, None, None,
                          "the repository has no commits yet, so nothing has been "
                          "approved before")

    toplevel = Path(git(repo, "rev-parse", "--show-toplevel").strip())
    try:
        rel = spec.relative_to(toplevel).as_posix()
    except ValueError:
        raise GitProblem(f"{spec} is not inside the repository at {toplevel}")

    if tag_override:
        content = file_at_tag(repo, tag_override, rel)
        if content is None:
            raise GitProblem(
                f"tag '{tag_override}' does not contain {rel}. Either the tag is "
                "wrong or the spec was moved after it was cut.")
        m = TAG_RE.match(tag_override)
        version = f"{m.group('major')}.{m.group('minor')}" if m else None
        return Resolution(spec_name, tag_override, version,
                          _write(content, out, tag_override),
                          f"using the tag given on the command line")

    tags = tags_for(repo, spec_name)

    if not tags:
        # The dangerous case. No tags can mean "first version ever" or "CI
        # cloned without them". Those must not look the same.
        if is_shallow(repo):
            raise GitProblem(
                f"no tags for '{spec_name}' and this is a SHALLOW clone, so they "
                "may simply not have been fetched. Checks 3 and 8 would be "
                "skipped without anyone noticing. Fix the checkout:\n"
                "    - uses: actions/checkout@v4\n"
                "      with:\n"
                "        fetch-depth: 0\n"
                "        fetch-tags: true")
        if not git(repo, "tag").strip():
            # No tags at all anywhere. Consistent with a repo that has never
            # approved anything.
            return Resolution(spec_name, None, None, None,
                              f"no spec has been approved in this repository yet")
        return Resolution(spec_name, None, None, None,
                          f"the repository has tags, but none for '{spec_name}', "
                          "so this spec has not been approved before")

    version_tuple, tag = tags[-1]
    content = file_at_tag(repo, tag, rel)
    if content is None:
        raise GitProblem(
            f"tag '{tag}' exists but does not contain {rel}. The spec was probably "
            "moved or renamed after that tag was cut; specs are never renamed, so "
            "this needs a human.")

    version = f"{version_tuple[0]}.{version_tuple[1]}"
    return Resolution(spec_name, tag, version, _write(content, out, tag),
                      f"the most recent approved version is {version}")


def _write(content: str, out: Path | None, tag: str) -> Path:
    if out is None:
        out = Path(tempfile.mkdtemp(prefix="baseline-")) / f"{tag}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content)
    return out


# ---------------------------------------------------------------- cli


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--repo", type=Path, help="defaults to the spec's own repository")
    ap.add_argument("--out", type=Path, help="where to write the extracted baseline")
    ap.add_argument("--tag", help="use this tag instead of looking for the newest")
    ap.add_argument("--json", dest="as_json", action="store_true")
    args = ap.parse_args(argv)

    if not args.spec.is_file():
        print(f"baseline: no such spec: {args.spec}", file=sys.stderr)
        return 2

    try:
        res = resolve(args.spec, args.repo, args.out, args.tag)
    except GitProblem as exc:
        if args.as_json:
            print(json.dumps({"found": False, "error": str(exc)}, indent=2))
        else:
            print(f"baseline: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps({
            "found": res.found,
            "spec": res.spec_name,
            "tag": res.tag,
            "version": res.version,
            "path": str(res.path) if res.path else None,
            "reason": res.reason,
        }, indent=2))
    elif res.found:
        print(res.path)
    else:
        print(f"baseline: none — {res.reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

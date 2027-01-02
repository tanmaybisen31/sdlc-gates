#!/usr/bin/env python3
"""Refuse a wrong or reused ticket before a command starts.

The design's own example: typing /draft-spec with a ticket that is already in
an approved spec should stop with

    DEMO-101 is already in applications v1.0. Use /update-spec with DEMO-142.

This is a rule, not AI judgement, which is why it is a script and not a
paragraph in a prompt.

    ticket_guard.py --project <dir> --ticket DEMO-142 --feature applications
                    --command {draft,update} [--json]

Exit: 0 go ahead · 1 refused, with a reason · 2 bad input
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("ticket_guard: pyyaml is required", file=sys.stderr)
    raise

TICKET_RE = re.compile(r"^[A-Z]{2,10}-\d+$")


def frontmatter(path: Path) -> dict:
    text = path.read_text()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    try:
        return yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return {}


def specs_in(project: Path) -> list[Path]:
    d = project / "specs"
    return sorted(d.glob("*.md")) if d.is_dir() else []


def spec_for_feature(project: Path, feature: str) -> Path | None:
    for p in specs_in(project):
        if frontmatter(p).get("spec", "").endswith(f"-{feature}"):
            return p
    # fall back on the filename convention
    found = sorted((project / "specs").glob(f"*-{feature}-spec.md")) \
        if (project / "specs").is_dir() else []
    return found[0] if found else None


def tickets_used(project: Path) -> dict[str, Path]:
    used: dict[str, Path] = {}
    for p in specs_in(project):
        for t in frontmatter(p).get("tickets") or []:
            used.setdefault(str(t), p)
    return used


def open_change_branches(project: Path, feature: str) -> list[str]:
    """Any branch that looks like an in-flight change to this feature."""
    try:
        out = subprocess.run(
            ["git", "-C", str(project), "branch", "-a", "--format=%(refname:short)"],
            capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    current = subprocess.run(["git", "-C", str(project), "rev-parse",
                              "--abbrev-ref", "HEAD"],
                             capture_output=True, text=True).stdout.strip()
    branches = []
    for b in out.split():
        name = b.split("origin/", 1)[-1]
        if name.startswith("spec/") and name != current:
            branches.append(name)
    return sorted(set(branches))


def decide(project: Path, ticket: str, feature: str, command: str) -> tuple[bool, str]:
    if not TICKET_RE.match(ticket):
        return False, (f"'{ticket}' does not look like a ticket ID. "
                       f"Use the form DEMO-142.")

    used = tickets_used(project)
    spec = spec_for_feature(project, feature)

    # Logical conflicts first. "You want the other command" is more useful
    # than "that folder is empty" when both are true, and it is the message
    # the design's own example asks for.
    if command == "draft" and spec is not None:
        fm = frontmatter(spec)
        return False, (
            f"{ticket} would start a new spec, but '{feature}' already exists "
            f"as {spec.name} v{fm.get('version')}.\n"
            f"Use /update-spec {project.name} {ticket} {feature} instead.")

    if ticket in used:
        where = used[ticket]
        fm = frontmatter(where)
        return False, (
            f"{ticket} is already in {where.name} v{fm.get('version')}. "
            f"A ticket is recorded once; a new change needs a new ticket.")

    ticket_dir = project / "requirements" / ticket
    if not ticket_dir.is_dir():
        return False, (
            f"there is no requirements/{ticket}/ folder.\n"
            f"Put what the business sent into one folder named exactly after "
            f"the ticket, then run the command again.")

    if not any(p.is_file() for p in ticket_dir.rglob("*")):
        return False, f"requirements/{ticket}/ is empty."

    if command == "draft":
        return True, f"no spec for '{feature}' yet and {ticket} is unused"

    # update
    if spec is None:
        return False, (
            f"there is no spec for '{feature}' to update.\n"
            f"Use /draft-spec {project.name} {ticket} {feature} to create it.")

    fm = frontmatter(spec)
    if fm.get("status") != "approved":
        return False, (
            f"{spec.name} is '{fm.get('status')}', not approved. "
            f"One open change at a time: finish v{fm.get('version')} first.")

    others = open_change_branches(project, feature)
    if others:
        return False, (
            f"another change to this spec is already open on "
            f"{', '.join(others)}.\nOne open change at a time — wait for it to "
            f"merge, or add this ticket to that change.")

    return True, (f"{spec.name} is approved at v{fm.get('version')} and "
                  f"{ticket} is unused")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--ticket", required=True)
    ap.add_argument("--feature", required=True)
    ap.add_argument("--command", required=True, choices=("draft", "update"))
    ap.add_argument("--json", dest="as_json", action="store_true")
    args = ap.parse_args(argv)

    if not args.project.is_dir():
        print(f"ticket_guard: no such project: {args.project}", file=sys.stderr)
        return 2

    ok, reason = decide(args.project, args.ticket, args.feature, args.command)

    if args.as_json:
        print(json.dumps({"allowed": ok, "reason": reason,
                          "ticket": args.ticket, "feature": args.feature}, indent=2))
    elif ok:
        print(f"ticket_guard: go ahead — {reason}")
    else:
        print(f"REFUSED: {reason}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

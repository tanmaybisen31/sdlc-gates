#!/usr/bin/env python3
"""Run the specification gate after every edit to a spec, and tell Claude.

This is the fast feedback loop. The BA never runs a command to find out what
is wrong: the moment a spec changes, the same checker CI will run looks at it
and the findings come back into the conversation as something to resolve.

It is deliberately NOT a control. The official result is the run in CI, which
nobody can skip. A hook on a laptop can be turned off, so anything that must
hold is enforced in the pipeline and this only shortens the loop.

Wired as a PostToolUse hook on Write|Edit. Claude Code sends the tool call as
JSON on stdin; exit code 2 feeds stderr back into the conversation.

Quiet by design:
  - says nothing at all when the edited file is not a spec
  - says nothing when the spec passes
  - reports blockers only, so a half-written draft is not nagged over every
    warning while the BA is still working on it
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
CORE = PLATFORM / "core"
STAGE1 = PLATFORM / "stage1_spec"
CHECKER = STAGE1 / "checks.py"
BASELINE = CORE / "baseline.py"
RULES = STAGE1 / "rules.yaml"

# How many findings to show before saying "and N more". A wall of text is
# ignored; three things to fix is a conversation.
MAX_SHOWN = 3


def is_spec(path: Path) -> bool:
    return path.suffix == ".md" and "specs" in path.parts


def resolve_baseline(spec: Path) -> str | None:
    try:
        proc = subprocess.run(
            [sys.executable, str(BASELINE), "--spec", str(spec), "--json"],
            capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            return None
        return json.loads(proc.stdout).get("path")
    except Exception:
        return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0   # not something we understand; stay out of the way

    tool_input = payload.get("tool_input") or {}
    raw = tool_input.get("file_path") or tool_input.get("path")
    if not raw:
        return 0

    spec = Path(raw)
    if not spec.is_file() or not is_spec(spec):
        return 0

    cmd = [sys.executable, str(CHECKER), "--spec", str(spec),
           "--rules", str(RULES), "--quiet", "--json", "/dev/stdout"]

    base = resolve_baseline(spec)
    if base:
        cmd += ["--baseline", base]

    ticket_dir = os.environ.get("SPEC_TICKET_DIR")
    if ticket_dir and Path(ticket_dir).is_dir():
        cmd += ["--ticket-dir", ticket_dir]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        report = json.loads(proc.stdout)
    except Exception as exc:
        # A broken hook must never block the BA's work. Say so and let it pass.
        print(f"[spec gate] could not run: {exc}", file=sys.stderr)
        return 0

    blockers = [f for c in report["checks"] for f in c["findings"]
                if f["severity"] == "blocker"]
    if not blockers:
        return 0

    lines = [f"The specification gate found {len(blockers)} thing(s) to resolve "
             f"in {spec.name} before it can be submitted:"]
    for f in blockers[:MAX_SHOWN]:
        where = f"line {f['line']}" if f.get("line") else (f.get("section") or "")
        req = f" ({f['requirement']})" if f.get("requirement") else ""
        lines.append(f"  · check {f['check_number']} {f['check_name']}{req}"
                     f"{' — ' + where if where else ''}")
        lines.append(f"    {f['finding']}")
        lines.append(f"    {f['fix']}")
    if len(blockers) > MAX_SHOWN:
        lines.append(f"  · and {len(blockers) - MAX_SHOWN} more.")

    lines.append("")
    lines.append("Ask the BA about whichever of these needs their judgement, "
                 "rather than guessing an answer. Fixing the wording is yours; "
                 "deciding what the requirement should say is theirs.")

    if not base:
        lines.append("")
        lines.append("Note: no approved baseline was found, so checks 3 and 8 "
                     "compared against nothing.")

    print("\n".join(lines), file=sys.stderr)
    return 2   # feeds stderr back into the conversation


if __name__ == "__main__":
    sys.exit(main())

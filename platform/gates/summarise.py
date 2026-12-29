#!/usr/bin/env python3
"""Turn a gate report into markdown for the pull request.

Rule 5 of the gate standard keeps the machine-readable report as evidence;
this is the human half. A BA should be able to read what is wrong without
opening a log, so the findings go in the job summary as a table.

    summarise.py <report.json> [--title "..."]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TICK, CROSS, WARN, DASH = "✅", "❌", "⚠️", "➖"


def summarise(report: dict, title: str = "Specification gate") -> str:
    counts = report["counts"]
    spec = report["spec"]
    passed = report["verdict"] == "PASS"

    head = f"{TICK} **PASS**" if passed else f"{CROSS} **FAIL**"
    lines = [
        f"## {title}",
        "",
        f"{head} · {counts['blockers']} blocker(s) · {counts['majors']} warning(s)",
        "",
        f"`{spec['name'] or '?'}` v{spec['version'] or '?'} · "
        f"rules `{report['rules_version']}` · mode `{report['severity_mode']}`",
        "",
    ]

    if report.get("baseline"):
        lines.append(f"Compared against the last approved version.")
    else:
        lines.append(
            "_No approved baseline — this is the first version of this spec, "
            "so checks 3 and 8 had nothing to compare against._")
    lines.append("")

    lines += ["| | Check | Result |", "|---|---|---|"]
    for c in report["checks"]:
        if c["status"] == "not_applicable":
            mark, result = DASH, f"n/a — {c['note']}"
        elif c["status"] == "pass":
            mark, result = TICK, "pass"
        else:
            worst = any(f["severity"] == "blocker" for f in c["findings"])
            mark = CROSS if worst else WARN
            n = len(c["findings"])
            result = f"{n} {'finding' if n == 1 else 'findings'}"
        lines.append(f"| {mark} | {c['number']}. {c['name']} | {result} |")

    findings = [f for c in report["checks"] for f in c["findings"]]
    if findings:
        lines += ["", "### What to fix", "",
                  "| Check | Where | Requirement | Finding | Fix |",
                  "|---|---|---|---|---|"]
        for f in findings:
            sev = "**blocker**" if f["severity"] == "blocker" else "warning"
            where = f["section"] or ""
            if f.get("line"):
                where = f"{where} line {f['line']}".strip()
            lines.append(
                f"| {f['check_number']}. {f['check_name']} ({sev}) "
                f"| {where or '—'} | {f.get('requirement') or '—'} "
                f"| {md(f['finding'])} | {md(f['fix'])} |")

    if not passed:
        lines += ["", "---", "",
                  "The gate does not judge whether a requirement is *right* — "
                  "that is the approver's call. It only asks whether the spec "
                  "is complete and testable enough to design from."]
    return "\n".join(lines) + "\n"


def md(text: str) -> str:
    """Make a finding safe to drop in a table cell."""
    return text.replace("|", "\\|").replace("\n", " ")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("report", type=Path)
    ap.add_argument("--title", default="Specification gate")
    args = ap.parse_args(argv)

    if not args.report.is_file():
        print(f"summarise: no such report: {args.report}", file=sys.stderr)
        return 2
    print(summarise(json.loads(args.report.read_text()), args.title), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())

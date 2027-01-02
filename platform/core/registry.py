"""How a gate is assembled and run. Mechanism for every stage.

A stage declares its checks with @check and never touches the loop that runs
them: adding check 10 is a new decorated function, not an edit here. That is
the whole point of keeping this file separate from any stage's rules.

A check that does not always apply says so itself, with `applies`. The runner
used to ask `if number == 9`, which put one stage's policy inside the shared
mechanism - the exact mistake this split exists to prevent.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report import Report, CheckResult, MAJOR  # noqa: E402

CHECKS: list = []


def check(number: int, key: str, name: str, applies=None, na_note: str = ""):
    """Register a check.

    applies  optional callable(doc, baseline, rules, ctx) -> bool. When it
             returns False the check is recorded as not applicable and is
             never called. Absent, the check always runs.
    na_note  what to print when it does not apply.
    """
    def wrap(fn):
        fn.meta = (number, key, name)
        fn.applies = applies
        fn.na_note = na_note
        CHECKS.append(fn)
        return fn
    return wrap


def run_checks(doc, baseline, rules, ctx, severity_mode: str) -> Report:
    report = Report(
        spec_path=str(doc.path),
        spec_name=doc.frontmatter.get("spec"),
        spec_version=str(doc.frontmatter.get("version")) if doc.frontmatter.get("version") else None,
        rules_version=str(rules.get("version", "?")),
        severity_mode=severity_mode,
        baseline=str(baseline.path) if baseline else None,
    )
    configured = rules.get("severity", {})

    for fn in CHECKS:
        number, key, name = fn.meta

        applies = getattr(fn, "applies", None)
        if applies is not None and not applies(doc, baseline, rules, ctx):
            report.results.append(CheckResult(
                key, number, name, "not_applicable",
                note=getattr(fn, "na_note", "")))
            continue

        findings = fn(doc, baseline, rules, ctx) or []

        for f in findings:
            if severity_mode == "warn":
                f.severity = MAJOR
            else:
                f.severity = configured.get(key, f.severity)

        report.results.append(CheckResult(
            key, number, name, "fail" if findings else "pass", findings))

    return report

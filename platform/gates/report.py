"""The shared report format for every gate.

Rule 6 of the gate standard: each finding names the rule, the location, the
requirement ID and the fix. Rule 5: a machine-readable report is kept with the
pull request. This module is the single place both of those are defined, so
every gate's output looks the same and the BA learns one format.

The report never judges whether a requirement is RIGHT. That is the approver's
call, and a gate that strays into it stops being deterministic.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict, field
from pathlib import Path

BLOCKER = "blocker"
MAJOR = "major"

# Shown instead of a severity when a check did not apply at all, e.g. check 9
# with no ui-references folder. Distinct from a pass: nothing was examined.
NOT_APPLICABLE = "not_applicable"


@dataclass
class Finding:
    check: str              # "check-4-testable"
    check_number: int
    check_name: str         # "Testable"
    severity: str           # blocker | major
    finding: str            # what is wrong
    fix: str                # what to do about it
    line: int | None = None
    section: str | None = None
    requirement: str | None = None   # the requirement ID, where there is one

    @property
    def where(self) -> str:
        bits = []
        if self.section:
            bits.append(self.section)
        if self.line:
            bits.append(f"line {self.line}")
        return ", ".join(bits) if bits else "—"


@dataclass
class CheckResult:
    check: str
    check_number: int
    check_name: str
    status: str                      # pass | fail | not_applicable
    findings: list[Finding] = field(default_factory=list)
    note: str | None = None          # why it was skipped, when applicable


@dataclass
class Report:
    spec_path: str
    spec_name: str | None
    spec_version: str | None
    rules_version: str
    severity_mode: str               # enforce | warn
    baseline: str | None
    results: list[CheckResult] = field(default_factory=list)

    # -------------------------------------------------- verdict

    @property
    def findings(self) -> list[Finding]:
        return [f for r in self.results for f in r.findings]

    @property
    def blockers(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == BLOCKER]

    @property
    def majors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == MAJOR]

    @property
    def passed(self) -> bool:
        return not self.blockers

    @property
    def verdict(self) -> str:
        return "PASS" if self.passed else "FAIL"

    # -------------------------------------------------- output

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "spec": {
                "path": self.spec_path,
                "name": self.spec_name,
                "version": self.spec_version,
            },
            "rules_version": self.rules_version,
            "severity_mode": self.severity_mode,
            "baseline": self.baseline,
            "counts": {
                "blockers": len(self.blockers),
                "majors": len(self.majors),
                "checks_run": sum(1 for r in self.results if r.status != "not_applicable"),
                "checks_not_applicable": sum(1 for r in self.results
                                             if r.status == "not_applicable"),
            },
            "checks": [
                {
                    "check": r.check,
                    "number": r.check_number,
                    "name": r.check_name,
                    "status": r.status,
                    "note": r.note,
                    "findings": [asdict(f) for f in r.findings],
                }
                for r in self.results
            ],
        }

    def write_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # sort_keys so two runs of the same input produce byte-identical files.
        path.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n")

    def to_text(self, colour: bool = False) -> str:
        def c(code, s):
            return f"\033[{code}m{s}\033[0m" if colour else s

        head = c("1;31", "FAIL") if not self.passed else c("1;32", "PASS")
        bits = [f"{len(self.blockers)} blocker(s)", f"{len(self.majors)} major(s)"]
        lines = [
            f"Specification gate: {head} · {' · '.join(bits)}",
            f"  spec {self.spec_name or '?'} v{self.spec_version or '?'} "
            f"· rules {self.rules_version} · mode {self.severity_mode}",
        ]
        if self.baseline:
            lines.append(f"  compared with {self.baseline}")
        else:
            lines.append("  no approved baseline — checks 3 and 8 compare nothing")
        lines.append("")

        for r in self.results:
            if r.status == "not_applicable":
                lines.append(f"  {r.check_number}. {r.check_name:<22} n/a   {r.note or ''}")
            elif not r.findings:
                lines.append(f"  {r.check_number}. {r.check_name:<22} {c('32', 'pass')}")
            else:
                worst = "FAIL" if any(f.severity == BLOCKER for f in r.findings) else "warn"
                tint = "31" if worst == "FAIL" else "33"
                lines.append(f"  {r.check_number}. {r.check_name:<22} {c(tint, worst)}")

        if self.findings:
            lines.append("")
            lines.append("Findings")
            lines.append("")
            for f in self.findings:
                tag = "BLOCKER" if f.severity == BLOCKER else "major  "
                req = f" · {f.requirement}" if f.requirement else ""
                lines.append(f"  [{tag}] check {f.check_number} · {f.where}{req}")
                lines.append(f"    {f.finding}")
                lines.append(f"    fix: {f.fix}")
                lines.append("")

        return "\n".join(lines)

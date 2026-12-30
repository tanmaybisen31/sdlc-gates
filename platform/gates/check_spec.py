#!/usr/bin/env python3
"""The Stage 1 specification gate: nine checks over one spec file.

It answers exactly one question — is this spec complete and testable enough to
design from? Whether a requirement is RIGHT is the BA's judgement, and this
never comments on it.

Pure by design: it takes paths and returns a verdict. All git knowledge lives
in baseline.py, so this is trivially testable and runs unchanged in a Claude
Code hook, in GitHub Actions, or in any other CI.

    check_spec.py --spec <path> [--baseline <path>] [--ticket-dir <path>]
                  [--rules <path>] [--json <out>] [--severity-mode {enforce,warn}]

Exit: 0 pass (warnings allowed) · 1 a blocker failed · 2 bad input
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report import Report, CheckResult, Finding, BLOCKER, MAJOR  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover
    print("check_spec: pyyaml is required (pip install pyyaml)", file=sys.stderr)
    raise

DEFAULT_RULES = Path(__file__).resolve().parent / "rules.yaml"

SECTION_RE = re.compile(r"^##\s+(?:(\d+)\s*[.\u00b7\-]\s*)?(.+?)\s*$")
REQ_RE = re.compile(r"^###\s+([A-Za-z]{2,5}-\d{1,4})\s*[\u00b7\-:]\s*(.*)$")
AC_RE = re.compile(r"^\s*[-*]\s+([A-Za-z]{2,5}-\d{1,4})\.(\d+)\s+(.*)$")
STATUS_RE = re.compile(r"^\*\*Status:\*\*\s*(.+?)\s*$")
TABLE_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")


# ---------------------------------------------------------------- parsing


@dataclass
class Requirement:
    id: str
    title: str
    line: int
    status: str | None = None
    acs: list[tuple[str, int, str]] = field(default_factory=list)  # (full id, line, text)
    body: list[str] = field(default_factory=list)

    def normalised(self) -> str:
        """For comparing one version of a requirement with another."""
        return "\n".join(l.strip() for l in self.body if l.strip())


@dataclass
class Section:
    name: str
    number: int | None
    start: int                  # 1-based line of the heading
    lines: list[str] = field(default_factory=list)
    content_lines: list[str] = field(default_factory=list)  # comments stripped

    def is_empty(self) -> bool:
        return not any(l.strip() for l in self.content_lines)

    def text(self) -> str:
        return "\n".join(self.content_lines)


class SpecDocument:
    """A parsed spec. Parsed once; every check reads this."""

    def __init__(self, path: Path, text: str):
        self.path = path
        self.text = text
        self.lines = text.splitlines()
        self.frontmatter: dict = {}
        self.frontmatter_lines: dict[str, int] = {}
        self.frontmatter_error: str | None = None
        self.sections: dict[str, Section] = {}
        self.section_order: list[str] = []
        self.requirements: list[Requirement] = []
        self.comment_mask: list[bool] = []
        self._parse()

    # -- helpers

    def line_no(self, idx: int) -> int:
        return idx + 1

    def section_for_line(self, line: int) -> str | None:
        best = None
        for s in self.sections.values():
            if s.start <= line and (best is None or s.start > self.sections[best].start):
                best = s.name
        return best

    # -- the parse

    def _parse(self) -> None:
        body_start = self._parse_frontmatter()
        self._mask_comments()
        self._parse_sections(body_start)
        self._parse_requirements()

    def _parse_frontmatter(self) -> int:
        if not self.lines or self.lines[0].strip() != "---":
            self.frontmatter_error = "the file does not start with a --- frontmatter block"
            return 0
        for i in range(1, len(self.lines)):
            if self.lines[i].strip() == "---":
                raw = "\n".join(self.lines[1:i])
                try:
                    parsed = yaml.safe_load(raw) or {}
                    if not isinstance(parsed, dict):
                        self.frontmatter_error = "the frontmatter is not a set of key: value pairs"
                    else:
                        self.frontmatter = parsed
                except yaml.YAMLError as exc:
                    self.frontmatter_error = f"the frontmatter is not valid YAML ({exc})"
                for n, line in enumerate(self.lines[1:i], start=2):
                    if ":" in line:
                        self.frontmatter_lines[line.split(":", 1)[0].strip()] = n
                return i + 1
        self.frontmatter_error = "the frontmatter block is never closed with ---"
        return 0

    def _mask_comments(self) -> None:
        """True where a line sits inside an HTML comment.

        The template is full of guidance comments. A section holding nothing
        but guidance is empty as far as the gate is concerned.
        """
        inside = False
        for line in self.lines:
            starts = "<!--" in line
            ends = "-->" in line
            if inside:
                self.comment_mask.append(True)
                if ends:
                    inside = False
            elif starts and not ends:
                self.comment_mask.append(True)
                inside = True
            elif starts and ends:
                self.comment_mask.append(True)
            else:
                self.comment_mask.append(False)

    def _parse_sections(self, start: int) -> None:
        current: Section | None = None
        for i in range(start, len(self.lines)):
            if self.comment_mask[i]:
                if current:
                    current.lines.append(self.lines[i])
                continue
            m = SECTION_RE.match(self.lines[i])
            if m:
                num, name = m.group(1), m.group(2).strip()
                current = Section(name=name,
                                  number=int(num) if num else None,
                                  start=self.line_no(i))
                self.sections[name] = current
                self.section_order.append(name)
            elif current:
                current.lines.append(self.lines[i])
                current.content_lines.append(self.lines[i])

    def _ac_text(self, i: int) -> str:
        """The whole criterion, including the lines it wraps onto.

        A criterion written Given / When / Then is long, so markdown wraps it.
        AC_RE is anchored to one line, so reading only group(3) silently
        truncates the text at the first newline: a criterion whose "then" sits
        on the second line was reported as having no "then", and the suggested
        fix was the thing the BA had already done. It cuts the other way too -
        check 5 looks for vague words in the same text, so a vague word past
        the wrap was never seen at all.

        A continuation is an indented, non-blank line that does not begin
        another bullet, heading, table row or bold field.
        """
        parts = [AC_RE.match(self.lines[i]).group(3).strip()]
        for j in range(i + 1, len(self.lines)):
            if self.comment_mask[j]:
                break
            nxt = self.lines[j]
            if not nxt.strip() or not nxt[:1].isspace():
                break
            if nxt.lstrip()[:1] in "-*#|" or nxt.lstrip().startswith("**"):
                break
            parts.append(nxt.strip())
        return " ".join(parts)

    def _parse_requirements(self) -> None:
        current: Requirement | None = None
        for i, line in enumerate(self.lines):
            if self.comment_mask[i]:
                continue
            m = REQ_RE.match(line)
            if m:
                current = Requirement(id=m.group(1), title=m.group(2).strip(),
                                      line=self.line_no(i))
                self.requirements.append(current)
                continue
            if current is None:
                continue
            if SECTION_RE.match(line):
                current = None
                continue
            current.body.append(line)
            sm = STATUS_RE.match(line.strip())
            if sm:
                current.status = sm.group(1)
            am = AC_RE.match(line)
            if am:
                current.acs.append((f"{am.group(1)}.{am.group(2)}",
                                    self.line_no(i), self._ac_text(i)))

    # -- convenience

    def all_acs(self) -> list[tuple[str, int, str]]:
        out = []
        for i, line in enumerate(self.lines):
            if self.comment_mask[i]:
                continue
            m = AC_RE.match(line)
            if m:
                out.append((f"{m.group(1)}.{m.group(2)}",
                            self.line_no(i), self._ac_text(i)))
        return out

    def table_rows(self, section: str) -> list[tuple[int, list[str]]]:
        sec = self.sections.get(section)
        if not sec:
            return []
        rows = []
        for offset, line in enumerate(sec.content_lines, start=1):
            m = TABLE_ROW_RE.match(line)
            if not m:
                continue
            cells = [c.strip() for c in m.group(1).split("|")]
            if all(set(c) <= set("-: ") for c in cells):   # separator row
                continue
            rows.append((sec.start + offset, cells))
        return rows


def version_tuple(v) -> tuple[int, ...] | None:
    if v is None:
        return None
    m = re.match(r"^(\d+)\.(\d+)$", str(v).strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


# ---------------------------------------------------------------- checks

CHECKS: list = []


def check(number: int, key: str, name: str):
    def wrap(fn):
        fn.meta = (number, key, name)
        CHECKS.append(fn)
        return fn
    return wrap


@check(1, "check-1-spec-details", "Spec details")
def check_spec_details(doc, baseline, rules, ctx):
    out = []
    cfg = rules["frontmatter"]
    if doc.frontmatter_error:
        return [Finding("check-1-spec-details", 1, "Spec details", BLOCKER,
                        doc.frontmatter_error,
                        "put a --- block at the top with spec, version, status, "
                        "owner and tickets", line=1)]
    for fieldname in cfg["required"]:
        value = doc.frontmatter.get(fieldname)
        if fieldname not in doc.frontmatter:
            out.append(Finding("check-1-spec-details", 1, "Spec details", BLOCKER,
                               f"the frontmatter has no '{fieldname}'",
                               f"add '{fieldname}:' to the block at the top", line=1))
        elif value is None or (isinstance(value, (str, list)) and not value):
            out.append(Finding("check-1-spec-details", 1, "Spec details", BLOCKER,
                               f"'{fieldname}' is empty",
                               f"give '{fieldname}' a value",
                               line=doc.frontmatter_lines.get(fieldname)))

    status = doc.frontmatter.get("status")
    if status and status not in cfg["status_values"]:
        out.append(Finding("check-1-spec-details", 1, "Spec details", BLOCKER,
                           f"status is '{status}'",
                           f"use one of: {', '.join(cfg['status_values'])}",
                           line=doc.frontmatter_lines.get("status")))

    version = doc.frontmatter.get("version")
    if version is not None and not re.match(cfg["version_pattern"], str(version)):
        out.append(Finding("check-1-spec-details", 1, "Spec details", BLOCKER,
                           f"version '{version}' is not in the form MAJOR.MINOR",
                           "write it like 1.1",
                           line=doc.frontmatter_lines.get("version")))

    tickets = doc.frontmatter.get("tickets")
    if isinstance(tickets, list):
        for t in tickets:
            if not re.match(cfg["ticket_pattern"], str(t)):
                out.append(Finding("check-1-spec-details", 1, "Spec details", BLOCKER,
                                   f"ticket '{t}' does not look like a ticket ID",
                                   "use the form DEMO-101",
                                   line=doc.frontmatter_lines.get("tickets")))
    elif tickets is not None and not isinstance(tickets, list):
        out.append(Finding("check-1-spec-details", 1, "Spec details", BLOCKER,
                           "tickets is not a list",
                           "write it as [DEMO-101] or [DEMO-101, DEMO-142]",
                           line=doc.frontmatter_lines.get("tickets")))
    return out


@check(2, "check-2-required-sections", "Required sections")
def check_required_sections(doc, baseline, rules, ctx):
    out = []
    cfg = rules["sections"]
    may_none = set(cfg.get("may_say_none", []))
    for name in cfg["required"]:
        sec = doc.sections.get(name)
        if sec is None:
            out.append(Finding("check-2-required-sections", 2, "Required sections", BLOCKER,
                               f"section '{name}' is missing",
                               f"add a '## {name}' heading from the template"))
            continue
        if sec.is_empty():
            hint = ('write "None" rather than leaving it blank'
                    if name in may_none else "fill it in")
            out.append(Finding("check-2-required-sections", 2, "Required sections", BLOCKER,
                               f"section '{name}' has a heading but no content",
                               hint, line=sec.start, section=name))

    scope = doc.sections.get("Scope")
    if scope and not scope.is_empty():
        text = scope.text().lower()
        if "out of scope" not in text:
            out.append(Finding("check-2-required-sections", 2, "Required sections", BLOCKER,
                               "Scope does not say what is out of scope",
                               "add an 'Out of scope' list; it is what stops scope "
                               "growing quietly between this stage and design",
                               line=scope.start, section="Scope"))
        else:
            after = scope.text()[text.index("out of scope"):]
            body = [l for l in after.splitlines()[1:] if l.strip() and l.strip() != "**"]
            if not any(l.strip().startswith(("-", "*")) and len(l.strip()) > 2 for l in body):
                out.append(Finding("check-2-required-sections", 2, "Required sections",
                                   BLOCKER, "'Out of scope' is empty",
                                   "name at least one thing this change does not do",
                                   line=scope.start, section="Scope"))
    return out


@check(3, "check-3-requirement-ids", "Requirement IDs")
def check_requirement_ids(doc, baseline, rules, ctx):
    out = []
    cfg = rules["requirements"]
    seen: dict[str, int] = {}
    prefixes: set[str] = set()

    for req in doc.requirements:
        if not re.match(cfg["id_pattern"], req.id):
            out.append(Finding("check-3-requirement-ids", 3, "Requirement IDs", BLOCKER,
                               f"'{req.id}' is not a valid requirement ID",
                               "use three digits, like DMO-004",
                               line=req.line, requirement=req.id))
            continue
        prefixes.add(req.id.split("-")[0])
        if req.id in seen:
            out.append(Finding("check-3-requirement-ids", 3, "Requirement IDs", BLOCKER,
                               f"{req.id} is used twice "
                               f"(also at line {seen[req.id]})",
                               "give this requirement the next free number; IDs are "
                               "never reused",
                               line=req.line, requirement=req.id))
        else:
            seen[req.id] = req.line

    if len(prefixes) > 1:
        out.append(Finding("check-3-requirement-ids", 3, "Requirement IDs", BLOCKER,
                           f"the spec mixes ID prefixes: {', '.join(sorted(prefixes))}",
                           "one spec is one feature and uses one prefix"))

    if baseline is not None:
        gone = {r.id for r in baseline.requirements} - set(seen)
        for rid in sorted(gone):
            out.append(Finding("check-3-requirement-ids", 3, "Requirement IDs", BLOCKER,
                               f"{rid} was in the approved version and has disappeared",
                               f"put {rid} back and mark it Withdrawn; a withdrawn "
                               "requirement stays in the file and its ID is never reused",
                               requirement=rid))
    return out


@check(4, "check-4-testable", "Testable")
def check_testable(doc, baseline, rules, ctx):
    out = []
    cfg = rules["acceptance"]
    markers = [m.lower() for m in cfg.get("markers", [])]

    for req in doc.requirements:
        own = [ac for ac in req.acs if ac[0].startswith(req.id + ".")]
        if not own:
            out.append(Finding("check-4-testable", 4, "Testable", BLOCKER,
                               f"{req.id} has no acceptance criterion",
                               f"add at least one, numbered {req.id}.1, written "
                               "Given / When / Then",
                               line=req.line, requirement=req.id))
            continue
        if cfg.get("require_given_when_then"):
            for ac_id, line, text in own:
                low = text.lower()
                missing = [m for m in markers if m not in low]
                if missing:
                    out.append(Finding("check-4-testable", 4, "Testable", BLOCKER,
                                       f"{ac_id} is not written as a testable example "
                                       f"(no {', '.join(missing)})",
                                       "write it as: Given <situation>, when <action>, "
                                       "then <observable outcome>",
                                       line=line, requirement=req.id))

    known = {r.id for r in doc.requirements}
    for ac_id, line, _ in doc.all_acs():
        parent = ac_id.rsplit(".", 1)[0]
        if parent not in known:
            out.append(Finding("check-4-testable", 4, "Testable", BLOCKER,
                               f"{ac_id} cites {parent}, which is not a requirement "
                               "in this spec",
                               f"renumber it under the requirement it belongs to",
                               line=line, requirement=parent))
    return out


@check(5, "check-5-measurable", "Measurable")
def check_measurable(doc, baseline, rules, ctx):
    out = []
    cfg = rules["measurable"]
    vague = [w.lower() for w in cfg["vague_words"]]
    sec_name = "Limits and targets"

    rows = doc.table_rows(sec_name)
    data_rows = [(ln, cells) for ln, cells in rows
                 if cells and cells[0].lower() not in ("what", "")]
    for line, cells in data_rows:
        what = cells[0]
        value = cells[1] if len(cells) > 1 else ""
        unit = cells[2] if len(cells) > 2 else ""
        req = cells[3] if len(cells) > 3 else None
        if not re.match(cfg["value_pattern"], value):
            out.append(Finding("check-5-measurable", 5, "Measurable", MAJOR,
                               f"'{what}' has a value of '{value}', which is not a number",
                               "give the number, for example 5",
                               line=line, section=sec_name,
                               requirement=req if req and req != "—" else None))
        if not unit:
            out.append(Finding("check-5-measurable", 5, "Measurable", MAJOR,
                               f"'{what}' has no unit",
                               "say what the number counts, for example "
                               "'applications per day'",
                               line=line, section=sec_name,
                               requirement=req if req and req != "—" else None))

    # Vague words, scoped to the limits table and acceptance criteria only.
    # Scanning the whole document flags ordinary prose and produces the kind of
    # false alarm that kills a pilot.
    scoped: list[tuple[int, str, str | None]] = []
    for line, cells in data_rows:
        scoped.append((line, " | ".join(cells), sec_name))
    for ac_id, line, text in doc.all_acs():
        scoped.append((line, text, "Requirements"))

    for line, text, section in scoped:
        low = text.lower()
        for word in vague:
            if re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", low):
                out.append(Finding("check-5-measurable", 5, "Measurable", MAJOR,
                                   f"'{word}' is not a measurable value",
                                   "replace it with a number and a unit",
                                   line=line, section=section))
                break
    return out


@check(6, "check-6-sensitive-data", "Sensitive data")
def check_sensitive_data(doc, baseline, rules, ctx):
    out = []
    cfg = rules["sensitive_data"]
    allowed = set(cfg["categories"])
    sec = doc.sections.get("Sensitive data")

    if sec and not sec.is_empty():
        m = re.search(r"\*\*Categories touched:\*\*\s*(.*)", sec.text())
        if not m or not m.group(1).strip():
            out.append(Finding("check-6-sensitive-data", 6, "Sensitive data", BLOCKER,
                               "the section does not say which categories are touched",
                               'list them, or write "none" — a script cannot tell an '
                               "empty section from a forgotten one",
                               line=sec.start, section="Sensitive data"))
        else:
            declared = [c.strip().lower() for c in re.split(r"[,/]| and ", m.group(1))
                        if c.strip()]
            unknown = [c for c in declared if c not in allowed]
            for c in unknown:
                out.append(Finding("check-6-sensitive-data", 6, "Sensitive data", BLOCKER,
                                   f"'{c}' is not a known data category",
                                   f"use one or more of: {', '.join(sorted(allowed))}",
                                   line=sec.start, section="Sensitive data"))

    # The scan the deck's version of this check lost. A spec is drafted from
    # emails and documents; real contact details get pasted in by accident, and
    # once committed they are in the history for good.
    for i, line in enumerate(doc.lines):
        if doc.comment_mask[i]:
            continue
        for pat in cfg["pii_patterns"]:
            m = re.search(pat["pattern"], line)
            if m:
                out.append(Finding("check-6-sensitive-data", 6, "Sensitive data", BLOCKER,
                                   f"this looks like a real {pat['name']}: "
                                   f"'{m.group(0)}'",
                                   pat["fix"],
                                   line=doc.line_no(i),
                                   section=doc.section_for_line(doc.line_no(i))))
                break
        else:
            if cfg.get("luhn_check_digit_runs"):
                for run in re.findall(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)", line):
                    digits = re.sub(r"\D", "", run)
                    if 13 <= len(digits) <= 19 and luhn_ok(digits):
                        out.append(Finding("check-6-sensitive-data", 6, "Sensitive data",
                                           BLOCKER,
                                           "this passes a card-number checksum, so it "
                                           "is probably a real card number",
                                           "remove it; a spec never needs one",
                                           line=doc.line_no(i),
                                           section=doc.section_for_line(doc.line_no(i))))
                        break
    return out


@check(7, "check-7-nothing-left-open", "Nothing left open")
def check_nothing_left_open(doc, baseline, rules, ctx):
    out = []
    cfg = rules["open_items"]
    for i, line in enumerate(doc.lines):
        for marker in cfg["markers"]:
            if re.search(rf"(?<![\w]){re.escape(marker)}(?![\w])", line):
                out.append(Finding("check-7-nothing-left-open", 7, "Nothing left open",
                                   BLOCKER,
                                   f"'{marker}' is still in the spec",
                                   "answer it, or take it out if it is out of scope",
                                   line=doc.line_no(i),
                                   section=doc.section_for_line(doc.line_no(i))))
                break
    for leftover in cfg["template_leftovers"]:
        if leftover in doc.text:
            idx = next(i for i, l in enumerate(doc.lines) if leftover in l)
            out.append(Finding("check-7-nothing-left-open", 7, "Nothing left open", BLOCKER,
                               f"the template text '{leftover}' is still here",
                               "fill it in, or delete the example block",
                               line=doc.line_no(idx)))
    return out


@check(8, "check-8-version", "Version and change log")
def check_version_and_changelog(doc, baseline, rules, ctx):
    out = []
    cfg = rules["versioning"]
    heading = cfg["changelog_heading"]
    sec = doc.sections.get(heading)
    current = version_tuple(doc.frontmatter.get("version"))

    if sec is None:
        return [Finding("check-8-version", 8, "Version and change log", BLOCKER,
                        f"there is no '{heading}' section",
                        f"add a '## {heading}' table with one row per version")]

    rows = doc.table_rows(heading)
    data_rows = [(ln, c) for ln, c in rows if c and version_tuple(c[0])]
    listed = {version_tuple(c[0]): (ln, c) for ln, c in data_rows}

    if current is None:
        return out  # check 1 has already reported the malformed version

    if current not in listed:
        out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                           f"the change log has no row for version "
                           f"{doc.frontmatter['version']}",
                           f"add a row naming the ticket and the requirement IDs "
                           f"that changed", line=sec.start, section=heading))

    if baseline is None:
        return out

    base = version_tuple(baseline.frontmatter.get("version"))
    if base is None:
        return out

    before = {r.id: r.normalised() for r in baseline.requirements}
    after = {r.id: r.normalised() for r in doc.requirements}
    changed = {rid for rid in set(before) | set(after)
               if before.get(rid) != after.get(rid)}

    # A spec sitting at its approved version with nothing changed IS the
    # approved version. Comparing it with itself and complaining that it has
    # not moved on is noise, and it is the NORMAL state: most specs in a repo
    # are approved and untouched. Gating every spec on every change would
    # otherwise keep main permanently red.
    if current == base and not changed:
        out.extend(_ticket_folder_untouched(ctx))
        return out

    expected = (base[0], base[1] + 1)
    if current == base and changed:
        ids = ", ".join(sorted(changed))
        out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                           f"the spec has changed since it was approved "
                           f"({ids}) but the version is still "
                           f"{doc.frontmatter['version']}",
                           f"raise the version to {expected[0]}.{expected[1]} and "
                           f"add a change log row; an approved version is never "
                           f"edited in place",
                           line=doc.frontmatter_lines.get("version")))
    elif current < base:
        out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                           f"version {doc.frontmatter['version']} is below the "
                           f"approved {baseline.frontmatter['version']}",
                           f"set the version to {expected[0]}.{expected[1]}",
                           line=doc.frontmatter_lines.get("version")))
    elif current != expected and current[0] == base[0]:
        out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                           f"version {doc.frontmatter['version']} skips ahead; the "
                           f"approved version is {baseline.frontmatter['version']}",
                           f"set the version to {expected[0]}.{expected[1]}",
                           line=doc.frontmatter_lines.get("version")))

    # The change-log row has to name exactly what a diff finds changed.
    if current in listed:
        line, cells = listed[current]
        # Scan for THIS spec's requirement prefix only. A plain [A-Z]{2,5}-\d{3}
        # also matches the ticket in the neighbouring column (DEMO-142 looks
        # exactly like a requirement ID), which made the passing fixture fail.
        prefixes = {r.id.split("-")[0] for r in doc.requirements} or {"[A-Z]{2,5}"}
        pattern = rf"(?:{'|'.join(sorted(prefixes))})-\d{{3}}"
        row_text = " ".join(cells)
        named = set(re.findall(pattern, row_text))
        for rid in sorted(changed - named):
            out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                               f"{rid} changed but the change log row for "
                               f"{doc.frontmatter['version']} does not mention it",
                               f"add {rid} to the row",
                               line=line, section=heading, requirement=rid))
        for rid in sorted(named - changed):
            out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                               f"the change log says {rid} changed, but it is "
                               "identical to the approved version",
                               f"take {rid} out of the row",
                               line=line, section=heading, requirement=rid))

    out.extend(_ticket_folder_untouched(ctx))
    return out


def _ticket_folder_untouched(ctx) -> list[Finding]:
    """The deck's fourth condition on check 8: approved ticket folders are untouched.

    intake.py records a sha256 per source file in ticket.yaml precisely so this
    can be proved rather than assumed. A request file edited after approval
    would otherwise change what the spec was derived from with no trace.
    """
    ticket_dir: Path | None = ctx.get("ticket_dir")
    if ticket_dir is None:
        return []
    manifest = ticket_dir / "ticket.yaml"
    if not manifest.is_file():
        return []   # no intake has run here; nothing to verify against

    try:
        data = yaml.safe_load(manifest.read_text()) or {}
    except yaml.YAMLError as exc:
        return [Finding("check-8-version", 8, "Version and change log", BLOCKER,
                        f"{manifest.name} is not valid YAML ({exc})",
                        "re-run intake to rebuild it")]

    out = []
    recorded = {s["path"]: s for s in data.get("sources", []) if "path" in s}

    for rel, entry in sorted(recorded.items()):
        f = ticket_dir / rel
        if not f.is_file():
            out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                               f"request file '{rel}' is recorded in "
                               f"{manifest.name} but is no longer there",
                               "put it back; approved ticket folders are never "
                               "edited, and a new change gets a new ticket folder"))
            continue
        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        if digest != entry.get("sha256"):
            out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                               f"request file '{rel}' has changed since intake ran",
                               "a request file is never edited in place; add a new "
                               "ticket folder for the new material and re-run intake"))

    on_disk = {p.relative_to(ticket_dir).as_posix()
               for p in ticket_dir.rglob("*")
               if p.is_file() and ".intake" not in p.parts and p.name != "ticket.yaml"}
    for rel in sorted(on_disk - set(recorded)):
        out.append(Finding("check-8-version", 8, "Version and change log", BLOCKER,
                           f"'{rel}' was added to the ticket folder after intake ran",
                           "re-run intake so it is read and recorded, or move it out"))
    return out


@check(9, "check-9-ui-references", "UI references")
def check_ui_references(doc, baseline, rules, ctx):
    """Only for UI/UX work. With no ui-references folder this never runs."""
    out = []
    cfg = rules["ui_references"]
    folder: Path | None = ctx.get("ui_folder")
    if folder is None:
        return out

    index = folder / cfg["index"]
    if not index.is_file():
        return [Finding("check-9-ui-references", 9, "UI references", BLOCKER,
                        f"{folder.name}/ has no {cfg['index']}",
                        f"add {cfg['index']} with one row per item, saying what to "
                        "take from it and which requirement it serves")]

    listed = index.read_text()
    on_disk = sorted(p.name for p in folder.iterdir()
                     if p.is_file() and p.name != cfg["index"])

    for name in on_disk:
        if name not in listed:
            out.append(Finding("check-9-ui-references", 9, "UI references", BLOCKER,
                               f"{name} is in {folder.name}/ but not in {cfg['index']}",
                               "add a row with a note on what to take from it and "
                               "its requirement ID"))

    if cfg.get("require_requirement_citation"):
        known = {r.id for r in doc.requirements}
        for row in listed.splitlines():
            if not row.strip().startswith("|"):
                continue
            if not any(n in row for n in on_disk) and "http" not in row:
                continue
            cited = set(re.findall(r"[A-Z]{2,5}-\d{3}", row))
            if not cited:
                out.append(Finding("check-9-ui-references", 9, "UI references", BLOCKER,
                                   f"an item in {cfg['index']} cites no requirement",
                                   "say which requirement ID the item is there for"))
            for rid in cited - known:
                out.append(Finding("check-9-ui-references", 9, "UI references", BLOCKER,
                                   f"{cfg['index']} cites {rid}, which is not a "
                                   "requirement in this spec",
                                   "cite a requirement that exists", requirement=rid))

    if cfg.get("require_local_copy"):
        for row in listed.splitlines():
            urls = re.findall(r"https?://\S+", row)
            if not urls:
                continue
            if not any(n in row for n in on_disk):
                out.append(Finding("check-9-ui-references", 9, "UI references", BLOCKER,
                                   f"a link in {cfg['index']} has no saved copy",
                                   "save a screenshot or PDF alongside it; live pages "
                                   "and boards change"))
    return out


# ---------------------------------------------------------------- driver


def load_rules(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def load_doc(path: Path) -> SpecDocument:
    return SpecDocument(path, path.read_text())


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
        findings = fn(doc, baseline, rules, ctx) or []

        for f in findings:
            if severity_mode == "warn":
                f.severity = MAJOR
            else:
                f.severity = configured.get(key, f.severity)

        if number == 9 and ctx.get("ui_folder") is None:
            report.results.append(CheckResult(
                key, number, name, "not_applicable",
                note="no ui-references folder, so this does not apply"))
            continue

        report.results.append(CheckResult(
            key, number, name, "fail" if findings else "pass", findings))

    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--baseline", type=Path,
                    help="the last approved version of this spec")
    ap.add_argument("--ticket-dir", type=Path,
                    help="the ticket folder, for check 9")
    ap.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    ap.add_argument("--json", dest="json_out", type=Path)
    ap.add_argument("--severity-mode", choices=("enforce", "warn"), default="enforce")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if not args.spec.is_file():
        print(f"check_spec: no such spec: {args.spec}", file=sys.stderr)
        return 2
    if not args.rules.is_file():
        print(f"check_spec: no such rules file: {args.rules}", file=sys.stderr)
        return 2

    rules = load_rules(args.rules)
    doc = load_doc(args.spec)
    baseline = None
    if args.baseline:
        if not args.baseline.is_file():
            print(f"check_spec: no such baseline: {args.baseline}", file=sys.stderr)
            return 2
        baseline = load_doc(args.baseline)

    ctx: dict = {}
    if args.ticket_dir:
        ctx["ticket_dir"] = args.ticket_dir
        folder = args.ticket_dir / rules["ui_references"]["folder"]
        if folder.is_dir():
            ctx["ui_folder"] = folder

    report = run_checks(doc, baseline, rules, ctx, args.severity_mode)

    if args.json_out:
        report.write_json(args.json_out)
    if not args.quiet:
        print(report.to_text(colour=sys.stdout.isatty()))

    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())

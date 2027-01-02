"""Reading a spec file: frontmatter, sections, requirements, criteria.

Mechanism, not policy. This knows how a spec document is SHAPED - where its
headings are, which lines are acceptance criteria, how a markdown table
parses. It has no opinion on whether any of it is good; that belongs to a
stage's own checks.

Stage 2 reads the same kind of document, so this lives in core rather than
inside the Stage 1 checker it was first written for.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("document: pyyaml is required (pip install pyyaml)", file=sys.stderr)
    raise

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

"""The spec template is a contract the checker parses.

If its shape changes, the Stage 1 checks break. These tests pin the shape, so a
well-meant edit to the template fails here rather than silently in the gate.

Stdlib unittest, not pytest: the checker must run on a BA's laptop with
nothing installed beyond pyyaml, and the tests should too.
"""

import re
import unittest
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "platform" / "stage1_spec" / "template.md"

REQUIRED_FRONTMATTER = ["spec", "version", "status", "owner", "tickets"]

REQUIRED_SECTIONS = [
    "Purpose",
    "Scope",
    "Users",
    "Requirements",
    "Limits and targets",
    "Sensitive data",
    "Assumptions and dependencies",
    "Change log",
]

# Tolerant of the separator, strict about the name: "## 1. Purpose" and
# "## 1 - Purpose" both resolve to "Purpose".
SECTION_RE = re.compile(r"^##\s+(?:(\d+)\s*[.\u00b7-]\s*)?(.+?)\s*$", re.M)
REQ_RE = re.compile(r"^###\s+([A-Z]{2,5}-\d{3})\s*\u00b7\s*(.+)$", re.M)
AC_RE = re.compile(r"^-\s+([A-Z]{2,5}-\d{3})\.(\d+)\s", re.M)


class SpecTemplate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = TEMPLATE.read_text()

    def test_template_exists_and_is_not_empty(self):
        self.assertTrue(TEMPLATE.is_file(), f"missing: {TEMPLATE}")
        self.assertGreater(len(self.text), 500)

    def test_frontmatter_carries_every_field_check_1_requires(self):
        fm = re.match(r"^---\n(.*?)\n---\n", self.text, re.S)
        self.assertIsNotNone(fm, "no YAML frontmatter block")
        keys = [line.split(":", 1)[0].strip()
                for line in fm.group(1).splitlines() if ":" in line]
        for field in REQUIRED_FRONTMATTER:
            self.assertIn(field, keys, f"check 1 requires frontmatter '{field}'")

    def test_sections_are_present_in_the_order_the_deck_defines(self):
        found = [name for _, name in SECTION_RE.findall(self.text)]
        self.assertEqual(found, REQUIRED_SECTIONS)

    def test_interfaces_touched_does_not_appear(self):
        """It moved to the stage 2 design record; the spec stays in business words."""
        self.assertNotIn("Interfaces touched", self.text)

    def test_open_questions_section_does_not_appear(self):
        """Deliberately removed: check 7 bans TBD and TODO instead."""
        found = [name.lower() for _, name in SECTION_RE.findall(self.text)]
        self.assertNotIn("open questions", found)

    def test_has_one_worked_requirement_block(self):
        ids = [rid for rid, _ in REQ_RE.findall(self.text)]
        self.assertIn("DMO-001", ids, "template needs a worked requirement")

    def test_every_acceptance_criterion_is_numbered_off_a_requirement(self):
        req_ids = {rid for rid, _ in REQ_RE.findall(self.text)}
        ac_parents = {parent for parent, _ in AC_RE.findall(self.text)}
        self.assertTrue(ac_parents, "template has no acceptance criteria")
        orphans = ac_parents - req_ids
        self.assertEqual(orphans, set(), f"AC cites unknown requirement: {orphans}")

    def test_worked_requirement_uses_given_when_then(self):
        """Check 4 tests for this structure, so the template must model it."""
        line = next(l for l in self.text.splitlines() if l.strip().startswith("- DMO-001.1"))
        for word in ("Given", "when", "then"):
            self.assertIn(word, line, f"worked AC is missing '{word}'")

    def test_example_block_is_present_and_marked_for_deletion(self):
        """Check 7 refuses a spec that still contains it, so it must be findable."""
        self.assertIn("DELETE THIS WHOLE BLOCK", self.text)
        self.assertIn("END EXAMPLE", self.text)

    def test_template_contains_no_real_looking_personal_data(self):
        """The template is the one file every spec starts from. It must be clean."""
        patterns = {
            "email": r"[\w.+-]+@[\w-]+\.[\w.]+",
            "long digit run": r"\b\d{9,}\b",
        }
        for label, pat in patterns.items():
            self.assertFalse(re.search(pat, self.text),
                             f"template contains something resembling {label}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

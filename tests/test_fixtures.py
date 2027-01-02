"""The fixtures are the checker's specification.

The Stage 1 checks get written against these, so their properties have to hold or
the checker's own tests prove nothing. In particular: each failing fixture must
differ from the passing one by exactly ONE line. If it differs by two, a test
that says "check 5 fired" cannot tell you which line caused it.
"""

import difflib
import re
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PASS = FIXTURES / "pass" / "demo-applications-spec.md"
BASELINE = FIXTURES / "baseline" / "demo-applications-spec.md"

EXPECTED_FAIL_FIXTURES = [
    "check-01-spec-details",
    "check-02-required-sections",
    "check-03-requirement-ids",
    "check-04-testable",
    "check-05-measurable",
    "check-06-sensitive-data",
    "check-07-nothing-left-open",
    "check-08-version",
]

REQ_RE = re.compile(r"^###\s+([A-Z]{2,5}-\d{3})\s*\u00b7", re.M)


def lines_changed(a_text, b_text):
    a, b = a_text.splitlines(), b_text.splitlines()
    return sum(i2 - i1 for tag, i1, i2, _, _ in
               difflib.SequenceMatcher(None, a, b).get_opcodes() if tag != "equal")


class PassAndBaseline(unittest.TestCase):
    def test_both_exist(self):
        self.assertTrue(PASS.is_file())
        self.assertTrue(BASELINE.is_file())

    def test_baseline_is_approved_and_pass_is_the_next_draft(self):
        base, nxt = BASELINE.read_text(), PASS.read_text()
        self.assertIn("version: 1.0", base)
        self.assertIn("status: approved", base)
        self.assertIn("version: 1.1", nxt)
        self.assertIn("status: draft", nxt)

    def test_no_requirement_id_disappears_between_versions(self):
        """Check 3's rule: a withdrawn requirement stays, its ID never reused."""
        before = set(REQ_RE.findall(BASELINE.read_text()))
        after = set(REQ_RE.findall(PASS.read_text()))
        self.assertEqual(before - after, set(), "an ID vanished between 1.0 and 1.1")
        self.assertEqual(after - before, {"DMO-006"}, "1.1 should add exactly DMO-006")

    def test_the_withdrawn_requirement_is_marked_not_deleted(self):
        self.assertIn("**Status:** Withdrawn in v1.1", PASS.read_text())

    def test_change_log_names_exactly_what_changed(self):
        row = next(l for l in PASS.read_text().splitlines() if l.startswith("| 1.1 |"))
        for rid in ("DMO-003", "DMO-004", "DMO-006"):
            self.assertIn(rid, row)
        for rid in ("DMO-001", "DMO-002", "DMO-005"):
            self.assertNotIn(rid, row, f"{rid} did not change, so it should not be listed")


class FailFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = PASS.read_text()

    def test_one_fixture_per_check_and_no_strays(self):
        found = sorted(p.stem for p in (FIXTURES / "fail").glob("*.md"))
        self.assertEqual(found, sorted(EXPECTED_FAIL_FIXTURES))

    def test_each_fixture_differs_by_exactly_one_line(self):
        for name in EXPECTED_FAIL_FIXTURES:
            with self.subTest(fixture=name):
                text = (FIXTURES / "fail" / f"{name}.md").read_text()
                self.assertEqual(lines_changed(self.src, text), 1)

    def test_each_fixture_actually_differs(self):
        for name in EXPECTED_FAIL_FIXTURES:
            with self.subTest(fixture=name):
                self.assertNotEqual((FIXTURES / "fail" / f"{name}.md").read_text(), self.src)


class UiReferenceFixtures(unittest.TestCase):
    """Check 9 reads a folder, so it cannot be a one-line change."""

    def _items(self, variant):
        d = FIXTURES / variant / "requirements" / "DEMO-142" / "ui-references"
        on_disk = {p.name for p in d.iterdir() if p.name != "references.md"}
        listed = (d / "references.md").read_text()
        return on_disk, listed

    def test_pass_variant_lists_every_item_on_disk(self):
        on_disk, listed = self._items("ui-pass")
        for item in on_disk:
            self.assertIn(item, listed)

    def test_fail_variant_has_an_item_missing_from_references(self):
        on_disk, listed = self._items("ui-fail")
        missing = {i for i in on_disk if i not in listed}
        self.assertEqual(missing, {"whiteboard.jpg"})

    def test_every_listed_item_cites_a_requirement_id(self):
        _, listed = self._items("ui-pass")
        rows = [l for l in listed.splitlines()
                if l.startswith("| ") and (".png" in l or ".jpg" in l)]
        self.assertTrue(rows)
        for row in rows:
            self.assertRegex(row, r"DMO-\d{3}", f"no requirement cited in: {row}")


class IntakeSample(unittest.TestCase):
    """3b: the mixed-format folder a BA actually produces."""

    SAMPLE = FIXTURES / "intake-sample" / "DEMO-142"
    SUPPORTED = {".md", ".txt", ".pdf", ".docx", ".eml", ".png", ".jpg", ".jpeg"}

    def test_sample_covers_the_formats_intake_must_read(self):
        suffixes = {p.suffix.lower() for p in self.SAMPLE.iterdir()}
        for needed in (".docx", ".pdf", ".jpg", ".txt"):
            self.assertIn(needed, suffixes, f"sample is missing a {needed}")

    def test_sample_contains_exactly_one_unsupported_file(self):
        """Intake must stop on this one rather than skip it silently."""
        unsupported = [p.name for p in self.SAMPLE.iterdir()
                       if p.suffix.lower() not in self.SUPPORTED]
        self.assertEqual(unsupported, ["roster-numbers.xlsx"])

    def test_the_binaries_are_real_files_not_placeholders(self):
        docx = self.SAMPLE / "change-request.docx"
        pdf = self.SAMPLE / "meeting-notes.pdf"
        self.assertGreater(docx.stat().st_size, 5_000)
        self.assertEqual(pdf.read_bytes()[:5], b"%PDF-")


if __name__ == "__main__":
    unittest.main(verbosity=2)

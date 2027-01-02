"""intake.py turns a BA's mixed-format ticket folder into readable text.

The behaviour that matters most is the refusal: a format we cannot read must
STOP the run and leave the folder untouched. A requirement lost because nobody
could open an attachment is the worst failure this system has, and it is
silent.
"""

import hashlib
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTAKE_PY = ROOT / "platform" / "stage1_spec" / "intake.py"
SAMPLE = ROOT / "tests" / "fixtures" / "intake-sample" / "DEMO-142"

spec = importlib.util.spec_from_file_location("intake", INTAKE_PY)
intake = importlib.util.module_from_spec(spec)
sys.modules["intake"] = intake   # @dataclass resolves annotations through sys.modules
spec.loader.exec_module(intake)


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-I", str(INTAKE_PY), *map(str, args)],
        capture_output=True, text=True)


class IntakeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ticket = self.tmp / "DEMO-142"
        shutil.copytree(SAMPLE, self.ticket)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def drop_unsupported(self):
        (self.ticket / "roster-numbers.xlsx").unlink()


class Refusal(IntakeBase):
    def test_unsupported_file_stops_the_run(self):
        r = run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("INTAKE STOPPED", r.stdout)
        self.assertIn("roster-numbers.xlsx", r.stdout)

    def test_refusal_names_the_file_and_suggests_a_fix(self):
        r = run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        self.assertIn("export the sheet to CSV", r.stdout)

    def test_refusal_writes_absolutely_nothing(self):
        """The output says nothing was written. It has to be true."""
        run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        self.assertFalse((self.ticket / ".intake").exists(),
                         "partial output left behind after a refusal")
        self.assertFalse((self.ticket / "ticket.yaml").exists())

    def test_a_scanned_pdf_is_refused_not_silently_empty(self):
        import pymupdf
        self.drop_unsupported()
        doc = pymupdf.open()
        doc.new_page()            # a page with no text layer at all
        doc.save(self.ticket / "scan.pdf")
        doc.close()

        r = run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        self.assertEqual(r.returncode, 1)
        self.assertIn("scan.pdf", r.stdout)
        self.assertIn("probably", r.stdout.lower())

    def test_a_corrupt_file_names_itself_rather_than_crashing(self):
        self.drop_unsupported()
        (self.ticket / "broken.docx").write_bytes(b"this is not a docx at all")
        r = run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        self.assertEqual(r.returncode, 1)
        self.assertIn("broken.docx", r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_empty_ticket_folder_is_refused(self):
        empty = self.tmp / "DEMO-999"
        empty.mkdir()
        r = run_cli(empty, "--feature", "applications", "--kind", "new")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no files", r.stderr)


class HappyPath(IntakeBase):
    def setUp(self):
        super().setUp()
        self.drop_unsupported()
        self.result = run_cli(self.ticket, "--feature", "applications", "--kind", "change")

    def test_it_succeeds(self):
        self.assertEqual(self.result.returncode, 0, self.result.stdout + self.result.stderr)

    def test_every_convertible_source_produced_text(self):
        out = self.ticket / ".intake"
        for name in ("change-request.docx", "email-from-ops.txt", "meeting-notes.pdf"):
            with self.subTest(source=name):
                extracted = out / f"{name}.md"
                self.assertTrue(extracted.is_file(), f"no extraction for {name}")
                self.assertGreater(len(extracted.read_text()), 100)

    def test_the_image_is_left_alone_for_claude_to_read(self):
        self.assertFalse((self.ticket / ".intake" / "whiteboard.jpg.md").exists())
        self.assertIn("vision", (self.ticket / "ticket.yaml").read_text())

    def test_docx_content_survives_including_its_table(self):
        text = (self.ticket / ".intake" / "change-request.docx.md").read_text()
        self.assertIn("# Change request", text)
        self.assertIn("daily application limit from three to five", text)
        self.assertIn("| Limit | 5 per day |", text)
        self.assertIn("|---|---|", text, "table has no markdown separator row")

    def test_pdf_content_survives_with_page_markers(self):
        text = (self.ticket / ".intake" / "meeting-notes.pdf.md").read_text()
        self.assertIn("## Page 1", text)
        self.assertIn("manual approval step is the bottleneck", text)

    def test_manifest_records_a_correct_sha256_for_every_source(self):
        manifest = (self.ticket / "ticket.yaml").read_text()
        for src in self.ticket.iterdir():
            if src.is_dir() or src.name == "ticket.yaml":
                continue
            with self.subTest(source=src.name):
                digest = hashlib.sha256(src.read_bytes()).hexdigest()
                self.assertIn(digest, manifest,
                              f"{src.name}: manifest hash does not match the file")

    def test_manifest_records_the_ticket_feature_and_kind(self):
        manifest = (self.ticket / "ticket.yaml").read_text()
        self.assertIn('ticket: "DEMO-142"', manifest)
        self.assertIn('feature: "applications"', manifest)
        self.assertIn("kind: change", manifest)


class Determinism(IntakeBase):
    """Gate rule 1: the same input always produces the same result."""

    def test_two_runs_produce_an_identical_manifest(self):
        self.drop_unsupported()
        run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        first = (self.ticket / "ticket.yaml").read_text()
        run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        second = (self.ticket / "ticket.yaml").read_text()
        self.assertEqual(first, second)

    def test_the_manifest_carries_no_timestamp(self):
        """A timestamp would make every run differ and break rule 1."""
        self.drop_unsupported()
        run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        manifest = (self.ticket / "ticket.yaml").read_text().lower()
        for word in ("generated_at", "timestamp", "created:"):
            self.assertNotIn(word, manifest)

    def test_rerunning_does_not_ingest_its_own_output(self):
        self.drop_unsupported()
        run_cli(self.ticket, "--feature", "applications", "--kind", "change")
        manifest = (self.ticket / "ticket.yaml").read_text()
        self.assertNotIn(".intake/", manifest.split("sources:")[1].split("extracted:")[0])
        self.assertEqual(manifest.count("path: "), 4, "should list exactly the 4 sources")


class Units(unittest.TestCase):
    def test_collect_excludes_intake_output_and_the_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "DEMO-1"
            (t / ".intake").mkdir(parents=True)
            (t / "a.md").write_text("hello")
            (t / ".intake" / "a.md.md").write_text("extracted")
            (t / "ticket.yaml").write_text("manifest")
            found = [p.name for p in intake.collect(t)]
            self.assertEqual(found, ["a.md"])

    def test_os_noise_is_recorded_as_ignored_not_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "DEMO-1"
            t.mkdir(parents=True)
            (t / "a.md").write_text("hello")
            (t / ".DS_Store").write_bytes(b"\x00\x01")
            sources, refusals, _ = intake.run(t, "f", "new", ".intake")
            self.assertEqual(refusals, [])
            methods = {s.path: s.method for s in sources}
            self.assertEqual(methods[".DS_Store"], "ignored")

    def test_every_supported_suffix_has_an_extractor_or_is_an_image(self):
        for suffix in intake.SUPPORTED:
            with self.subTest(suffix=suffix):
                self.assertTrue(suffix in intake.EXTRACTORS or suffix in intake.IMAGE_SUFFIXES)


if __name__ == "__main__":
    unittest.main(verbosity=2)

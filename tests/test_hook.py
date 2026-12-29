"""The hook that puts findings in front of the BA without being asked.

Two properties matter more than the findings themselves. It must be SILENT
when there is nothing to say, or it becomes noise people learn to ignore. And
it must never break the BA's work, because it is a convenience, not a control
— the official result is the run in CI.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "platform" / "hooks" / "spec_check_hook.py"
FIX = ROOT / "tests" / "fixtures"


def fire(file_path, env=None):
    payload = json.dumps({"tool_name": "Edit",
                          "tool_input": {"file_path": str(file_path)}})
    return subprocess.run([sys.executable, "-I", str(HOOK)],
                          input=payload, capture_output=True, text=True,
                          env=env, timeout=120)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.specs = self.tmp / "demo-app" / "specs"
        self.specs.mkdir(parents=True)
        self.spec = self.specs / "demo-applications-spec.md"
        shutil.copy(FIX / "pass" / "demo-applications-spec.md", self.spec)


class StaysQuiet(Base):
    def test_says_nothing_about_a_file_that_is_not_a_spec(self):
        other = self.tmp / "README.md"
        other.write_text("# not a spec")
        r = fire(other)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stderr.strip(), "")

    def test_says_nothing_about_a_markdown_file_outside_specs(self):
        other = self.tmp / "demo-app" / "notes.md"
        other.write_text("# notes")
        r = fire(other)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stderr.strip(), "")

    def test_says_nothing_when_the_spec_is_clean(self):
        r = fire(self.spec)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr.strip(), "")

    def test_says_nothing_about_a_file_that_no_longer_exists(self):
        missing = self.specs / "deleted-spec.md"
        r = fire(missing)
        self.assertEqual(r.returncode, 0)


class SpeaksUp(Base):
    def setUp(self):
        super().setUp()
        s = self.spec.read_text()
        s = s.replace(
            "- DMO-005.1 Given an application the applicant made, when they "
            "cancel it before the gig starts, then it no longer counts towards "
            "the daily limit.",
            "- DMO-005.1 It can be cancelled.")
        self.spec.write_text(s)
        self.r = fire(self.spec)

    def test_exits_2_so_the_findings_reach_claude(self):
        self.assertEqual(self.r.returncode, 2)

    def test_names_the_check_the_requirement_and_the_fix(self):
        self.assertIn("check 4", self.r.stderr)
        self.assertIn("DMO-005", self.r.stderr)
        self.assertIn("Given", self.r.stderr)

    def test_tells_claude_to_ask_rather_than_invent_the_answer(self):
        """The split that keeps the BA in charge of what the system does."""
        self.assertIn("Ask the BA", self.r.stderr)
        self.assertIn("theirs", self.r.stderr)

    def test_warns_that_nothing_was_compared_when_there_is_no_baseline(self):
        self.assertIn("no approved baseline", self.r.stderr.lower())


class DoesNotNag(Base):
    def test_shows_at_most_three_findings_then_counts_the_rest(self):
        """A wall of text gets ignored; three things to fix is a conversation."""
        s = self.spec.read_text()
        for n in ("001", "002", "003", "005", "006"):
            s = s.replace(f"- DMO-{n}.1 Given", f"- DMO-{n}.1 Broken criterion for")
        self.spec.write_text(s)
        r = fire(self.spec)
        self.assertEqual(r.returncode, 2)
        shown = r.stderr.count("· check ")
        self.assertLessEqual(shown, 3, "too many findings shown at once")
        self.assertIn("more.", r.stderr)

    def test_reports_blockers_only_not_warnings(self):
        """A half-written draft should not be nagged over every warning."""
        s = self.spec.read_text()
        s = s.replace("| Daily application limit | 5 | applications per day | DMO-004 |",
                      "| Daily application limit | a few | per day | DMO-004 |")
        self.spec.write_text(s)
        r = fire(self.spec)
        self.assertEqual(r.returncode, 0, "a major alone should not interrupt")
        self.assertEqual(r.stderr.strip(), "")


class NeverBreaksTheWork(unittest.TestCase):
    """It is a convenience. If it cannot do its job it gets out of the way."""

    def test_garbage_on_stdin_is_ignored(self):
        r = subprocess.run([sys.executable, "-I", str(HOOK)],
                           input="not json at all", capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)

    def test_empty_stdin_is_ignored(self):
        r = subprocess.run([sys.executable, "-I", str(HOOK)],
                           input="", capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)

    def test_a_payload_with_no_file_path_is_ignored(self):
        r = subprocess.run([sys.executable, "-I", str(HOOK)],
                           input=json.dumps({"tool_input": {}}),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

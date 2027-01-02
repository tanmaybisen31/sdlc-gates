"""The guard that stops a command before it starts.

Its job is the design's own example: typing /draft-spec with a ticket already
in an approved spec should say "use /update-spec", not produce a second spec.
A rule, not AI judgement, which is why it is a script.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "platform" / "stage1_spec" / "ticket_guard.py"
FIX = ROOT / "tests" / "fixtures"

spec = importlib.util.spec_from_file_location("ticket_guard", GUARD)
tg = importlib.util.module_from_spec(spec)
sys.modules["ticket_guard"] = tg
spec.loader.exec_module(tg)


def run(project, ticket, feature, command):
    return subprocess.run(
        [sys.executable, "-I", str(GUARD), "--project", str(project),
         "--ticket", ticket, "--feature", feature, "--command", command],
        capture_output=True, text=True)


class Project(unittest.TestCase):
    """A project with an approved applications spec at v1.0."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.p = self.tmp / "demo-app"
        (self.p / "specs").mkdir(parents=True)
        shutil.copy(FIX / "baseline" / "demo-applications-spec.md",
                    self.p / "specs" / "demo-applications-spec.md")
        self.add_ticket("DEMO-142")

    def add_ticket(self, name, content="a new request"):
        d = self.p / "requirements" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "request.md").write_text(content)
        return d


class Drafting(Project):
    def test_refuses_when_the_feature_already_has_a_spec(self):
        r = run(self.p, "DEMO-142", "applications", "draft")
        self.assertEqual(r.returncode, 1)
        self.assertIn("already exists", r.stderr)

    def test_the_refusal_names_the_command_they_actually_want(self):
        r = run(self.p, "DEMO-142", "applications", "draft")
        self.assertIn("/update-spec", r.stderr)

    def test_allows_a_feature_that_has_no_spec_yet(self):
        r = run(self.p, "DEMO-142", "payments", "draft")
        self.assertEqual(r.returncode, 0, r.stderr)


class Updating(Project):
    def test_allows_an_unused_ticket_against_an_approved_spec(self):
        r = run(self.p, "DEMO-142", "applications", "update")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_refuses_a_ticket_already_recorded_in_the_spec(self):
        """DEMO-101 is in the approved v1.0's tickets list."""
        self.add_ticket("DEMO-101")
        r = run(self.p, "DEMO-101", "applications", "update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("already in", r.stderr)

    def test_refuses_when_the_spec_is_still_a_draft(self):
        """One open change at a time."""
        s = self.p / "specs" / "demo-applications-spec.md"
        s.write_text(s.read_text().replace("status: approved", "status: draft"))
        r = run(self.p, "DEMO-142", "applications", "update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("not approved", r.stderr)

    def test_refuses_a_feature_with_no_spec_to_update(self):
        r = run(self.p, "DEMO-142", "payments", "update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("/draft-spec", r.stderr)


class Prerequisites(Project):
    def test_refuses_a_malformed_ticket_id(self):
        r = run(self.p, "demo142", "applications", "update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("does not look like a ticket ID", r.stderr)

    def test_refuses_when_there_is_no_ticket_folder(self):
        r = run(self.p, "DEMO-900", "applications", "update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no requirements/DEMO-900/ folder", r.stderr)

    def test_refuses_an_empty_ticket_folder(self):
        (self.p / "requirements" / "DEMO-901").mkdir(parents=True)
        r = run(self.p, "DEMO-901", "applications", "update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("is empty", r.stderr)

    def test_a_missing_project_exits_2_not_1(self):
        r = run(self.tmp / "nope", "DEMO-142", "applications", "update")
        self.assertEqual(r.returncode, 2)


class OneOpenChangeAtATime(Project):
    def test_refuses_when_another_spec_branch_is_open(self):
        subprocess.run(["git", "init", "-q", str(self.p)], check=True)
        for cfg in (("user.email", "t@e.com"), ("user.name", "T")):
            subprocess.run(["git", "-C", str(self.p), "config", *cfg], check=True)
        subprocess.run(["git", "-C", str(self.p), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.p), "commit", "-qm", "init"], check=True)
        subprocess.run(["git", "-C", str(self.p), "branch", "spec/DEMO-200"], check=True)
        r = run(self.p, "DEMO-142", "applications", "update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("already open", r.stderr)
        self.assertIn("spec/DEMO-200", r.stderr)


class JsonOutput(Project):
    def test_machine_readable_for_a_caller(self):
        r = subprocess.run(
            [sys.executable, "-I", str(GUARD), "--project", str(self.p),
             "--ticket", "DEMO-142", "--feature", "applications",
             "--command", "update", "--json"],
            capture_output=True, text=True)
        data = json.loads(r.stdout)
        self.assertTrue(data["allowed"])
        self.assertEqual(data["ticket"], "DEMO-142")


if __name__ == "__main__":
    unittest.main(verbosity=2)
